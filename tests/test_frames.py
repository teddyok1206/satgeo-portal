"""Draft isolation, publication conflicts and exact byte preservation."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from app import frames, management, project_links, workflow


@pytest.fixture
def study(tmp_path: Path) -> Path:
    path = tmp_path.resolve() / "projects/sample"
    workflow.initialize(path, "Sample", False)
    return path


def identity(study: Path) -> tuple[int, int]:
    return study.stat().st_dev, study.stat().st_ino


def change(study: Path, text: str) -> frames.Save:
    return frames.Save(
        action="save-frame",
        project_id=study.name,
        text=text,
        revision=frames.read(study, identity(study))["revision"],
    )


def test_blank_and_update(study: Path) -> None:
    draft = study / frames.NAME
    assert draft.read_bytes() == b""
    assert frames.NAME in (study / "AGENTS.md").read_text()
    assert "datasheets/" in (study / "AGENTS.md").read_text()
    others = {p: p.read_bytes() for p in study.iterdir() if p != draft}
    edit = change(study, "## Abstract\n\n연구 계획\n\n## Introduction\n\n## Method\n")
    saved = frames.save(study, identity(study), edit)
    assert draft.read_bytes() == edit.text.encode()
    assert saved == frames.read(study, identity(study))
    assert saved["revision"] != edit.revision
    assert others == {p: p.read_bytes() for p in study.iterdir() if p != draft}
    with pytest.raises(management.Denied, match="작성자"):
        frames.save(study, identity(study), edit)
    assert draft.read_text() == edit.text


def test_external_save_during_exchange(study: Path) -> None:
    edit = change(study, "Browser draft")
    existing = study / frames.NAME
    swap = frames._swap
    calls = []

    def race(parent: int, temp: str) -> None:
        if not calls:
            competing = study / "external.md"
            competing.write_text("Saved elsewhere")
            competing.replace(existing)
        calls.append(True)
        swap(parent, temp)

    with patch.object(frames, "_swap", race), pytest.raises(management.Denied, match="작성자"):
        frames.save(study, identity(study), edit)
    assert len(calls) == 2 and existing.read_text() == "Saved elsewhere"
    assert not list(study.glob(".portal-frame-*"))


@pytest.mark.parametrize(
    "kind", ["absent", "symlink", "hardlink", "readonly", "sensitive", "too-large", "binary"]
)
def test_reject_unsafe_target(study: Path, kind: str) -> None:
    draft = study / frames.NAME
    edit = change(study, "Updated")
    other = study.parent / "other.md"
    other.write_text("Other")
    if kind in ("absent", "symlink", "hardlink"):
        draft.unlink()
        if kind == "symlink":
            draft.symlink_to(other)
        if kind == "hardlink":
            os.link(other, draft)
            os.link(other, study.parent / "other-extra.md")
    elif kind == "readonly":
        draft.chmod(0o400)
        edit = change(study, "New")
    elif kind == "sensitive":
        draft.write_text("password: test")
    elif kind == "too-large":
        draft.write_bytes(b"x" * (frames.LIMIT + 1))
    else:
        draft.write_bytes(b"\xff\x00")
    if kind != "readonly":
        with pytest.raises((ValueError, OSError, management.Denied)):
            frames.read(study, identity(study))
    with pytest.raises((ValueError, OSError, management.Denied)):
        frames.save(study, identity(study), edit)
    assert other.read_text() == "Other"


def test_independent_frame_scope(study: Path) -> None:
    local = study.parents[1] / "local"
    local.mkdir(mode=0o700)
    config = dict(
        root=str(study.parents[1]),
        excluded=["blocked"],
        frame_folders={"sample": study.stat().st_ino},
    )
    links = project_links.Links(config, local)
    assert not links.edit_frames and not links.active()
    assert frames.read(*links.manuscript("sample"))["text"] == ""
    with pytest.raises(ValueError):
        links.manuscript("another")
    with patch("app.safe.directory", side_effect=AssertionError), pytest.raises(management.Denied):
        links.manuscript("blocked")
    original = links.manuscript("sample")
    study.rename(study.parent / "archived")
    study.mkdir()
    (study / "frame.md").write_text("Other study")
    with pytest.raises(ValueError):
        frames.read(*original)


def test_plain_text_rejection(study: Path) -> None:
    for text in ("\x00", "password: example", "가" * frames.LIMIT):
        with pytest.raises(management.Denied):
            frames.save(study, identity(study), change(study, text))
    assert (study / frames.NAME).read_bytes() == b""
