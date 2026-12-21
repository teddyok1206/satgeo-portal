"""Read registered previews sequentially and report only aggregate validation."""

import asyncio
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))


async def check_catalog(cache: Path) -> dict[str, Any]:
    """Verify each bounded preview on the loopback app without any socket or other service."""
    from app import api, index

    app = api.create_app(index.ROOT, cache, registry_dir=None)
    counts: Counter[str] = Counter()
    failures = []
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=api.URL
    ) as browser:
        catalog = (await browser.get("/api/catalog")).raise_for_status().json()
        versions = (await browser.get("/api/modules")).raise_for_status().json()
        for exp in catalog["experiments"]:
            for result in [exp, *exp["runs"]]:
                for item in result["artifacts"]:
                    preview = item["preview"]
                    counts[preview] += 1
                    if preview == "metadata":
                        continue
                    response = await browser.get("/api/artifacts/" + item["id"])
                    if response.status_code != 200 or not response.content:
                        failures.append((exp["experiment_id"], item["id"], response.status_code))
                        continue
                    if preview == "csv":
                        assert len(response.json()["rows"]) <= 151
                    if preview == "image":
                        assert response.headers["content-type"].startswith("image/")
    return dict(
        indexed_at=catalog["indexed_at"],
        projects=len(catalog["projects"]),
        experiments=len(catalog["experiments"]),
        runs=sum(len(e["runs"]) for e in catalog["experiments"]),
        previews=dict(counts),
        unavailable=failures,
        issues=len(catalog["issues"]),
        modules=list(versions),
        nodes=len(catalog["graph"]["nodes"]),
        edges=len(catalog["graph"]["edges"]),
    )


def main() -> None:
    """Build a temporary index and record only a validation summary."""
    with tempfile.TemporaryDirectory(dir=BASE / ".local") as temp:
        result = asyncio.run(check_catalog(Path(temp) / "cache.json"))
    print(json.dumps(result))
    (BASE / ".local/preview-checks.json").write_text(json.dumps(result, indent=2))
    if result["unavailable"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
