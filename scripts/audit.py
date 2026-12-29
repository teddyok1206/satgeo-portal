"""Check Git blobs and paths without reading untracked files or printing matches."""

import hashlib
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 768 * 1024
ROOT_FILES = {
    "AGENTS.md",
    "README.md",
    "CHANGELOG.md",
    "LICENSE",
    "VERSION",
    "Makefile",
    ".gitignore",
    "portal",
    "pyproject.toml",
    "doctor.sh",
    "version.sh",
    "start.sh",
    "main.py",
    "setup.sh",
    "update.sh",
}
PATHS = (
    r"\.github/workflows/[a-z0-9_-]+\.yml",
    r"(?:app|scripts|tests)/[a-zA-Z0-9_-]+\.(?:py|sh)",
    r"docs/[a-z0-9-]+\.md",
    r"config/[a-z-]+\.example\.yaml",
    r"views/default\.yaml",
    r"environment/(?:README.md|environment.yml|environment-osx-arm64.txt|requirements-pip.txt|requirements-dev.txt)",
    r"schemas/[a-z-]+\.schema\.json",
    r"templates/(?:full|run|minimal|module|registry)/(?:runs/r01/)?[a-zA-Z0-9_.-]+",
    r"demo/projects/demo/publications\.yaml",
    r"demo/projects/demo/(?:experiments/DEMO-[0-9]+_curve/(?:runs/r[0-9]+/)?[a-z.]+|series/DEMO/view.yaml)",
    r"web/(?:package(?:-lock)?\.json|tsconfig\.json|\.gitignore|\.prettierignore)",
    r"web/src/motion/(?:tokens|presets|transitions|hooks)\.ts",
    r"web/src/science/[a-z-]+\.(?:ts|tsx|css)",
    r"templates/science/(?:make_example\.py|projects/orbit/experiments/ORB-001/(?:(?:runs/r0[12]/run|view|experiment)\.yaml|[a-z-]+\.json))",
    r"web/src/motion/provider\.tsx",
    r"web/(?:scripts|src|tests)/(?:modules/[a-z0-9-]+/)?[a-z0-9.-]+\.(?:ts|tsx|mjs|svg|json|css|html)",
)
# Reviewed README screenshots of synthetic data. Any other image, or a changed one, is refused.
IMAGES = {
    "docs/images/home.png": "061d63f1ef101646415d8e2568e82558ca2c5c79fea24e1e43960f96b15fc167",
    "docs/images/compare.png": "dc99b99d347a31986002d22c0adc52797e54f3ceee75bf30da50dd68ae150351",
    "docs/images/graph.png": "07403a874fcc7c4c67e715aa030d0b5a733df4460de0b34c3404365f9b10c472",
    "docs/images/library.png": "de946e7ee9983b5eb0350d1a75a0cf425d3665b88deb0d2a476b8bfc86597e4f",
}
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|"
    r"\bgh[pousr]_[A-Za-z0-9]{24,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"\bsk-[a-zA-Z0-9_-]{22,}|\bxox[baprs]-[\w-]{20,}|"
    r"(?i:\b(?:token|api[_-]?key|secret|password)\s*[:=]\s*[\x22']?[a-z0-9_+/.=-]{20,})|"
    r"(?i:bearer\s+[\w.~-]{24,})|https?://[^\s/@:]+:[^\s/@]+@|"
    r"/(?:Users|home|Volumes)/[A-Za-z0-9_][\w.-]*/|[A-Za-z]:\\Users\\[\w.-]+"
)
DENY_EXT = {
    ".log",
    ".key",
    ".pem",
    ".db",
    ".sqlite",
    ".zip",
    ".npy",
    ".tif",
    ".png",
    ".mp4",
    ".pdf",
    ".jpg",
    ".env",
}


def git(*args: str) -> bytes:
    """Run local Git plumbing against this checkout only, ignoring optional locks."""
    return subprocess.check_output(
        [
            "git",
            "--no-optional-locks",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.hooksPath=/dev/null",
            *args,
        ],
        cwd=ROOT,
    )


def allowed(path: str) -> bool:
    """Accept only explicit source families, including the built-in synthetic demo."""
    if path in IMAGES:
        return True
    name = PurePosixPath(path)
    return (path in ROOT_FILES or any(re.fullmatch(pattern, path) for pattern in PATHS)) and not (
        name.suffix.lower() in DENY_EXT
        or ".." in name.parts
        or name.name.endswith("-review.md")
        or name.name == "registry.generated.ts"
        or any(
            x in name.parts
            for x in (".local", ".git", ".env", "node_modules", "dist", ".registered")
        )
    )


def inspect(blob: bytes, path: str = "") -> bool:
    """Refuse binary, oversized, credential-like and private-path content."""
    if path in IMAGES:
        return hashlib.sha256(blob).hexdigest() == IMAGES[path]
    if len(blob) > LIMIT or b"\0" in blob:
        return False
    try:
        return not SECRET.search(blob.decode("utf8"))
    except UnicodeError:
        return False


def main() -> int:
    """Audit the index and optionally all reachable committed file versions."""
    if git("rev-parse", "--show-toplevel").decode().strip() != str(ROOT):
        raise SystemExit("잘못된 저장소")
    bad = 0
    count = 0
    size = 0
    checked: set[str] = set()

    def check(record: bytes, staged: bool) -> None:
        nonlocal count, size, bad
        info, path = record.split(b"\t", 1)
        parts = info.decode().split()
        if staged:
            mode, oid, stage = parts
            count += 1
            if stage != "0":
                bad += 1
        else:
            mode, _, oid = parts
        name = path.decode("utf8", errors="replace")
        if mode not in {"100644", "100755"} or not allowed(name):
            print("범위 또는 형식 오류", name if allowed(name) else "비허용 경로")
            bad += 1
            return
        if oid in checked and not staged:
            return
        length = int(git("cat-file", "-s", oid))
        if staged:
            size += length
        if length > LIMIT or not inspect(git("cat-file", "blob", oid), name):
            print("내용 검사 실패", name)
            bad += 1
        checked.add(oid)

    for record in git("ls-files", "--stage", "-z").split(b"\0"):
        if record:
            check(record, True)
    revisions = git("rev-list", "--all").decode().splitlines() if "--tracked" in sys.argv else []
    for revision in revisions:
        if not inspect(git("show", "-s", "--format=%B", revision)):
            bad += 1
        for record in git("ls-tree", "-rz", revision).split(b"\0"):
            if record:
                check(record, False)
    print(f"Git {count} files · {size} bytes · {len(revisions)} commits · {bad} warnings")
    return int(bool(bad or not count))


if __name__ == "__main__":
    sys.exit(main())
