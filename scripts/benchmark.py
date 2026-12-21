"""Time a cold index, one publication and a no-change poll on temporary metadata."""

import json
import os
import resource
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import browse, discovery


def measure(count: int) -> dict[str, float]:
    """Use 30 synthetic projects, one tiny declaration per experiment, no rasters."""
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        for n in range(count):
            project = f"lab-{n % 30:02}"
            folder = root / "projects" / project / "experiments" / f"SIM-{n:05}_trace"
            folder.mkdir(parents=True)
            record = folder / "experiment.yaml"
            record.write_text(
                f'schema_version: "1.0"\nproject_id: {project}\nseries_id: SIM\nexperiment_id: SIM-{n:05}\ntitle: Synthetic sample {n}\nstatus: planned\n'
            )
        cache = root / "snapshot.json"
        engine = discovery.Incremental(root, cache)
        start = time.perf_counter()
        data = engine.refresh()
        first = time.perf_counter()
        assert data and len(data["experiments"]) == count and not data["issues"]
        summary = browse.compact(data)
        elapsed = time.perf_counter() - first
        start_query = time.perf_counter()
        match = browse.search(data, f"SIM-{count - 1:05}", "", 0, 50)
        query = time.perf_counter() - start_query
        assert match["total"] == 1
        size = len(json.dumps(browse.search(data, "", "", 0, 50), separators=(",", ":")).encode())
        del data
        record.write_text(record.read_text().replace("planned", "running"))
        change = time.perf_counter()
        update = engine.refresh()
        changed = engine.changed
        end = time.perf_counter()
        assert (
            update
            and changed == 1
            and sum(e["status"] == "running" for e in update["experiments"]) == 1
        )
        poll = time.perf_counter()
        assert engine.refresh() is None
        quiet = time.perf_counter() - poll
        return dict(
            count=count,
            full_s=round(first - start, 4),
            incremental_s=round(end - change, 4),
            idle_s=round(quiet, 4),
            search_ms=round(query * 1000, 3),
            summary_ms=round(elapsed * 1000, 3),
            catalog_bytes=cache.stat().st_size,
            summary_bytes=len(summary),
            page_bytes=size,
            peak_rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        )


if __name__ == "__main__":
    os.nice(12)
    for count in (100, 1000, 10000):
        print(json.dumps(measure(count)), flush=True)
