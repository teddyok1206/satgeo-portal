"""Check scoped scientific media, detached renderers and snapshot merging."""

import asyncio
import hashlib
import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI, Request

from app import api, artifacts, science


def test_single_ranges_and_invalid_intervals() -> None:
    assert science.interval("bytes=3-5", 8) == (3, 6)
    assert science.interval("bytes=-3", 8) == (5, 8)
    assert science.interval("bytes=0-99", 8) == (0, 8)
    for item in ["bytes=-", "bytes=-0", "bytes=0-1,2-3", "bytes=4-1", "bytes=8-"]:
        with pytest.raises(ValueError):
            science.interval(item, 8)


def test_public_json_requires_safe_fields_and_stable_revision(tmp_path: Path) -> None:
    request = Request({"type": "http", "headers": []})
    root = tmp_path.resolve()
    path = root / "samples.json"
    for value in ['{"credential":"x"}', '{"a":NaN}', '{"x":1e9999}']:
        path.write_text(value)
        handle = artifacts.describe(root, path.name)
        with pytest.raises(ValueError):
            science.stream(root, path.name, handle["id"], request)
    path.write_text('{"x":1,"x":2}')
    expected = artifacts.describe(root, path.name)["id"]
    assert json.loads(science.stream(root, path.name, expected, request).body) == {"x": 2}
    path.write_text('{"x":3}')
    with pytest.raises(ValueError):
        science.stream(root, path.name, expected, request)


def test_sealed_media_and_common_binding(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    base = root / "sample"
    folder = base / "data"
    folder.mkdir(parents=True)
    source = folder / "values.csv"
    source.write_text("x,y\n1,2\n")
    item = artifacts.describe(base, "data/values.csv")
    pin = item["id"]
    common = dict(item, id="snapshot", preview="metadata", path="sample/data/values.csv")
    run = dict(common, id="execution")
    snapshot = dict(
        issues=[],
        experiments=[dict(key="study/A", artifacts=[common], runs=[dict(artifacts=[run])])],
    )
    manifest = dict(
        schema_version=1,
        id="study",
        root="sample",
        title="Study",
        files={item["path"]: pin},
        entries=[
            dict(
                key="study/A",
                id="a",
                views=[dict(id="one", src=item["path"], artifact=common["id"])],
            )
        ],
    )
    sub = root / ".local/collections"
    sub.mkdir(parents=True)
    (sub / "study.mjs").write_text("export function mount() {}")
    (sub / "study.json").write_text(json.dumps(manifest))
    files = {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sub.iterdir()
    }
    collection = science.Collection(root, root, files, "study")
    bound = collection.connect(snapshot)
    assert set(bound) == {"snapshot"} and run["preview"] == "metadata"
    assert bound["snapshot"][1]["id"] == pin and common["preview"] == "csv"
    app = FastAPI()
    science.mount(app, {"study": collection})

    async def exercise() -> None:
        url = "/api/collections/study/data-root/data/values.csv"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=api.URL
        ) as client:
            partial = await client.get(url, headers={"Range": "bytes=0-2"})
            assert partial.status_code == 206 and partial.content == b"x,y"
            assert partial.headers["content-range"] == "bytes 0-2/8"
            assert (await client.get(url, headers={"Range": "bytes=8-"})).status_code == 416
            assert (await client.get(url + ".tmp")).status_code == 404
            assert (await client.post(url)).status_code == 405
            source.write_text("x,y\n2,1\n")
            assert (await client.get(url)).status_code == 404
            source.unlink()
            source.symlink_to(sub / "study.json")
            assert (await client.get(url)).status_code == 404

    asyncio.run(exercise())
    (sub / "study.mjs").write_text("changed")
    with pytest.raises(ValueError):
        science.Collection(root, root, files, "study")


def test_quarantined_supplement_does_not_publish_artifacts(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    main = api.Catalog(root, root / "base.json")
    extra = api.Catalog(root, root / "extra.json")
    main.data = dict(
        experiments=[dict(key="lab/One", artifacts=[])],
        projects=[],
        issues=[],
        storage=[],
        publications=[],
        indexed_at="a",
        graph=dict(nodes=[], edges=[]),
    )
    main.frozen = True
    main.attach({}, extra)
    for key, visible in [("lab/Two", True), ("lab/one", False)]:
        extra.cache.write_text(
            json.dumps(
                dict(
                    main.baseline,
                    indexed_at="b",
                    experiments=[dict(key=key, runs=[], artifacts=[dict(id="new")])],
                )
            )
        )
        main.refresh()
        assert ("new" in main.incoming) == visible
        assert len(main.data["experiments"]) == 1 + int(visible)
        extra.cache.unlink()


def test_only_pinned_native_artifacts_can_supply_exact_bytes(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    result = root / "measurement.csv"
    original = b"sample,value\r\n01,0.1234567890123456\r\n"
    result.write_bytes(original)
    pin = artifacts.describe(root, result.name)["id"]
    view = dict(src="/api/science/" + pin, artifact=pin)
    entry = dict(key="study/E-001", views=[view])

    def approved() -> set[str]:
        return science.reviewed_artifacts([dict(entries=[entry])])

    assert approved() == {pin}
    request = Request({"type": "http", "headers": []})
    stream = science.stream(root, result.name, pin, request, reviewed=pin in approved())

    async def consume() -> bytes:
        return b"".join([block async for block in stream.body_iterator])

    assert asyncio.run(consume()) == original
    result.write_bytes(original + b"02,4\n")
    assert artifacts.describe(root, result.name)["id"] not in approved()
    with pytest.raises(ValueError):
        science.stream(root, result.name, pin, request, reviewed=True)
    for wrong in (
        "data/measurement.csv",
        "/api/science/" + pin + "?q=1",
        "/api/science/" + "a" * 32,
    ):
        view["src"] = wrong
        assert not approved()
    view["src"] = "/api/science/" + pin
    entry.pop("key")
    assert not approved()
