"""Export only pip distributions and check all lock records before publication."""

import importlib.metadata
import re
import sys
from pathlib import Path


def export(folder: Path) -> None:
    """Check that no private channel or absolute path can enter a lock."""
    builds = (folder / "environment-osx-arm64.txt").read_text()
    for line in builds.splitlines():
        if line.startswith("#") or line == "@EXPLICIT":
            continue
        if not re.fullmatch(
            r"https://conda\.anaconda\.org/conda-forge/(osx-arm64|noarch)/[\w.+-]+#[a-f0-9]{32}",
            line,
        ):
            raise ValueError("Unrecognized package channel")
    records = []
    for dist in importlib.metadata.distributions():
        name = dist.metadata["Name"]
        if re.search("/" + re.escape(name.lower()) + r"-\d", builds):
            continue
        records.append(name + "==" + dist.version)
    if not all(re.fullmatch(r"[\w.-]+==[\w.+-]+", x) for x in records):
        raise ValueError("Invalid distribution name")
    (folder / "requirements-pip.txt").write_text(
        "".join(x + "\n" for x in sorted(records, key=str.lower))
    )


if __name__ == "__main__":
    export(Path(sys.argv[1]))
