"""Tests for the project library: listing limits, ID-only opening and request origin."""

import asyncio
import os
import subprocess
import unicodedata
from pathlib import Path

import httpx
import pytest
import yaml

from app import api, index, library, planning

URL = "http://127.0.0.1:18787"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path.resolve() / "projects" / "radio"
    (folder / "literature" / "antenna").mkdir(parents=True)
    (folder / "refs").mkdir()
    (folder / "project.yaml").write_text(
        'schema_version: "1.0"\nid: radio\ntitle: Radio\n', encoding="utf-8"
    )
    for name in ("literature/paper.pdf", "literature/antenna/조사.hwpx", "refs/old.pdf"):
        (folder / name).write_bytes(b"x")
    return folder


def _paths(folder: Path) -> set[str]:
    return {f["path"] for g in library.listing(folder)["groups"] for f in g["files"]}


def _write(folder: Path, name: str, data: dict) -> None:
    (folder / name).write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def test_listing_shows_documents_only(project: Path) -> None:
    for name in ("run.command", "tool.app", "page.html", "macro.xlsm", "script.py"):
        (project / "literature" / name).write_bytes(b"x")
    (project / "literature" / ".hidden.pdf").write_bytes(b"x")
    (project / "literature" / "link.pdf").symlink_to(project / "refs" / "old.pdf")
    os.link(project / "literature/paper.pdf", project / "copy1.pdf")
    assert _paths(project) == {"literature/paper.pdf", "literature/antenna/조사.hwpx"}
    os.link(project / "literature/paper.pdf", project / "copy2.pdf")
    assert _paths(project) == {"literature/antenna/조사.hwpx"}
    groups = {g["path"]: g for g in library.listing(project)["groups"]}
    assert groups["literature"]["left_out"] == 7
    assert groups["datasheets"]["exists"] is False


def test_registered_folders_stay_inside_the_project(project: Path) -> None:
    outside = project.parent / "outside"
    outside.mkdir()
    (outside / "private.pdf").write_bytes(b"x")
    (project / "jump").symlink_to(outside)
    paths = ["refs", "../outside", "/etc", "jump", ".git", "missing"]
    declaration = {
        "schema_version": 1,
        "project_id": "radio",
        "folders": [{"path": p} for p in paths],
    }
    _write(project, "library.yaml", declaration)
    assert _paths(project) == {
        "literature/paper.pdf",
        "literature/antenna/조사.hwpx",
        "refs/old.pdf",
    }
    assert library.listing(project)["issues"]
    _write(project, "library.yaml", dict(declaration, project_id="other"))
    assert "refs/old.pdf" not in _paths(project)


def test_private_papers_and_mixed_folders(project: Path) -> None:
    names = (
        "manual.pdf",
        "Shadow_Fleets.pdf",
        "contract.pdf",
        "대리인신분증사본.pdf",
        "통장사본.pdf",
    )
    for name in names:
        (project / "refs" / name).write_bytes(b"x")
    # macOS often stores Korean names decomposed.
    (project / "refs" / unicodedata.normalize("NFD", "카드정보.docx")).write_bytes(b"x")
    row: dict = {"path": "refs"}
    declaration = {"schema_version": 1, "project_id": "radio", "folders": [row]}
    _write(project, "library.yaml", declaration)
    shown = {Path(p).name for p in _paths(project) if p.startswith("refs/")}
    assert shown == {"old.pdf", "manual.pdf", "Shadow_Fleets.pdf", "contract.pdf"}
    row["files"] = ["manual.pdf", "통장사본.pdf"]
    _write(project, "library.yaml", declaration)
    assert {p for p in _paths(project) if p.startswith("refs/")} == {"refs/manual.pdf"}
    with pytest.raises(FileNotFoundError):
        library.resolve(project, planning.document_id("refs/contract.pdf"))


def test_planning_files_are_validated_and_described(project: Path) -> None:
    item = {"id": "I-1", "type": "product", "title": "Radio", "status": "candidate"}
    record = {"schema_version": 1, "project_id": "radio"}
    _write(
        project,
        "planning.yaml",
        dict(record, items=[dict(item, files=["refs/old.pdf", "datasheets/none.pdf"])]),
    )
    files = planning.read_detail(project, [])["items"][0]["files"]
    assert [f["openable"] for f in files] == [True, False]
    assert library.resolve(project, files[0]["id"]) == "refs/old.pdf"
    summary = planning.catalog_summary(planning.load(project)[0])
    assert "old.pdf" not in str(summary)
    _write(project, "planning.yaml", dict(record, items=[dict(item, files=["frame.md"])]))
    with pytest.raises(ValueError, match="허용되지 않는"):
        planning.load(project, strict=True)


def test_open_needs_a_click_in_this_portal(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lab = project.parents[1]
    cache = lab / "cache.json"
    catalog = index.build(lab)
    assert "paper.pdf" not in str(catalog)
    index.publish(cache, catalog)
    calls: list[list[str]] = []

    def run(command: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(library.subprocess, "run", run)
    monkeypatch.setattr(library.sys, "platform", "darwin")
    app = api.create_app(root=lab, cache=cache, registry_dir=None)
    doc = planning.document_id("literature/paper.pdf")
    path = f"/api/library/projects/radio/open/{doc}"
    good = {"Origin": URL, "Sec-Fetch-Site": "same-origin", "X-Portal-Library": "open"}

    async def check() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=URL) as client:
            assert (await client.get("/api/library/projects/radio")).status_code == 403
            res = await client.get(
                "/api/library/projects/radio", headers={"X-Portal-Library": "read"}
            )
            assert res.json()["groups"][0]["files"]
            for key in good:
                headers = {k: v for k, v in good.items() if k != key}
                assert (await client.post(path, headers=headers)).status_code == 403
            evil = dict(good, Origin="http://evil.invalid")
            assert (await client.post(path, headers=evil)).status_code == 403
            assert (await client.post(path, headers=good, content=b"x")).status_code == 403
            assert (await client.post(path + "?a=1", headers=good)).status_code == 403
            unknown = path[:-16] + "0" * 16
            assert (await client.post(unknown, headers=good)).status_code == 404
            other = path.replace("/radio/", "/none/")
            assert (await client.post(other, headers=good)).status_code == 404
            assert not calls
            assert (await client.post(path, headers=good)).status_code == 200
            reveal = dict(good, **{"X-Portal-Library": "reveal"})
            assert (
                await client.post(path.replace("/open/", "/reveal/"), headers=reveal)
            ).status_code == 200

    asyncio.run(check())
    target = str(project / "literature/paper.pdf")
    assert calls == [["/usr/bin/open", target], ["/usr/bin/open", "-R", target]]
