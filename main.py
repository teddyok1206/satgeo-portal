"""Standalone SATGEO portal entry point. Invoke via ./portal."""

import argparse
import json
import logging
import platform
import re
import subprocess
import sys
from pathlib import Path

# Isolated mode excludes the working directory and user packages.
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))


def main() -> int:
    """Dispatch offline producer, indexing, verification and local server commands."""
    from app import (
        contract,
        control,
        daily,
        extensions,
        index,
        lineage,
        personal,
        planning,
        safe,
        settings,
    )

    if daily.installed():
        result = daily.dispatch(sys.argv[1] if len(sys.argv) > 1 else "--help", sys.argv[2:])
        if result is not None:
            return result

    parser = argparse.ArgumentParser(prog="./portal")
    commands = parser.add_subparsers(dest="operation", required=True)
    contract.add_commands(commands)
    control.add_commands(commands)
    personal.add_commands(commands)
    extensions.add_commands(commands)
    commands.add_parser("validate-publications").add_argument("project", type=Path)
    commands.add_parser("validate-planning").add_argument("project", type=Path)
    configure = commands.add_parser("configure")
    mode = configure.add_mutually_exclusive_group(required=True)
    mode.add_argument("--root")
    mode.add_argument("--demo", action="store_true")
    mode.add_argument("--empty", action="store_true")
    configure.add_argument("--replace", action="store_true")
    configure.set_defaults(func=settings.configure)
    audit = commands.add_parser("audit")
    audit.add_argument("--tracked", action="store_true")
    for name in ("start", "stop", "status", "reindex", "doctor", "test"):
        commands.add_parser(name)
    commands.add_parser("_serve", help=argparse.SUPPRESS).add_argument("token")
    commands.add_parser("modules")
    commands.add_parser("validate-services").add_argument(
        "directory", nargs="?", type=Path, default=settings.SERVICES
    )
    commands.add_parser("validate-view").add_argument("path", type=Path)
    inspect = commands.add_parser("inspect-view")
    inspect.add_argument("key", help="project_id/experiment_id")
    inspect.add_argument("--run")
    inspect.add_argument("--save", help="Exclusive local snapshot name")
    commands.add_parser("browser-test").add_argument("--app-preview", action="store_true")
    commands.add_parser("live-test")
    args = parser.parse_args()
    if hasattr(args, "func"):
        return args.func(args)
    action = args.operation
    if action == "validate-publications":
        try:
            count = len(lineage.read(args.project.absolute()))
            print(f"OK · 성과 문서 {count}건 · 출처 해석은 doctor에서 확인하세요.")
            return 0
        except (OSError, ValueError, TypeError):
            print("publications.yaml 경로 또는 형식 오류", file=sys.stderr)
            return 2
    if action == "validate-planning":
        try:
            data, _ = planning.load(args.project.absolute(), strict=True)
            print(
                f"OK · 조사 {len(data['items'])} · 결정 {len(data['decisions'])} · 계획 {len(data['plans'])}"
            )
            return 0
        except (OSError, ValueError, TypeError) as exc:
            print(f"planning.yaml 오류: {exc}", file=sys.stderr)
            return 2
    if action == "audit":
        return subprocess.call(
            [
                sys.executable,
                "-I",
                str(BASE / "scripts/audit.py"),
                *(["--tracked"] if args.tracked else []),
            ],
            cwd=BASE,
        )
    if settings.ERROR and action in ("start", "doctor", "reindex", "inspect-view", "_serve"):
        print("로컬 설정 또는 연구 경로 확인 필요 · .local/config/portal.yaml", file=sys.stderr)
        return 2
    if action == "validate-services":
        from app import registry

        try:
            data = registry.load(args.directory.absolute() if args.directory else None)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(f"OK · Apps {len(data['applications'])} · Services {len(data['services'])}")
        return 0
    if action in ("validate-view", "modules", "inspect-view"):
        from app import views

        try:
            if action == "modules":
                print(json.dumps(views.registry(), ensure_ascii=False, indent=2))
                return 0
            if action == "validate-view":
                views.validate_view(args.path.absolute())
                print("OK · View v1")
                return 0
            catalog = index.build(index.ROOT)
            experiment = next(x for x in catalog["experiments"] if x["key"] == args.key)
            selected = (
                next(r for r in experiment["runs"] if r["run_id"] == args.run)
                if args.run
                else experiment
            )
            effective = selected["view"]
            encoded = json.dumps(effective, ensure_ascii=False, indent=2)
            print(encoded)
            if args.save:
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", args.save):
                    raise ValueError("Invalid snapshot name")
                directory = settings.LOCAL / "view-snapshots"
                directory.mkdir(mode=0o700, exist_ok=True)
                if directory.is_symlink():
                    raise ValueError("Unsafe snapshot directory")
                snapshot = dict(
                    experiment=args.key,
                    run=args.run,
                    indexed_at=catalog["indexed_at"],
                    artifacts=experiment["artifacts"] + (selected["artifacts"] if args.run else []),
                    view=effective,
                )
                with (directory / (args.save + ".json")).open("x") as out:
                    json.dump(snapshot, out, ensure_ascii=False, indent=2)
            return int(
                bool(effective.get("issues"))
                or any(p.get("error") for t in effective["tabs"] for p in t["panels"])
            )
        except (ValueError, KeyError, StopIteration, OSError) as error:
            print(
                "View 확인 실패",
                str(error) if isinstance(error, ValueError) else type(error).__name__,
                file=sys.stderr,
            )
            return 2
    if action in ("browser-test", "live-test"):
        script = "browser_check.py" if action == "browser-test" else "live_services.py"
        if action == "browser-test" and args.app_preview and settings.ADAPTER:
            try:
                safe.file_info(settings.LOCAL, "checks/research_browser.py")
            except (OSError, ValueError):
                print("로컬 검증 코드가 없거나 안전한 파일이 아닙니다.", file=sys.stderr)
                return 2
            script = str(settings.LOCAL / "checks/research_browser.py")
        options = ["--app-preview"] if getattr(args, "app_preview", False) else []
        return subprocess.call(
            [sys.executable, "-I", str(BASE / "scripts" / script), *options], cwd=BASE
        )
    if action == "test":
        return subprocess.call(
            [sys.executable, "-E", "-s", "-m", "pytest", "-q", "tests"], cwd=BASE
        )
    if action == "reindex":
        data = index.rebuild()
        print(
            f"프로젝트 {len(data['projects'])} · 실험 {len(data['experiments'])} · 확인 필요 {len(data['issues'])}"
        )
        for message in data["issues"][:12]:
            print(message)
        return 0
    if action == "doctor":
        from app import api, registry

        try:
            registered = registry.load()
            print(f"앱 {len(registered['applications'])} · 서비스 {len(registered['services'])}")
        except ValueError:
            print("서비스 등록 확인 필요 · ./portal validate-services")
            return 1
        data = index.build(index.ROOT)
        web = all(
            (api.DIST / file).is_file() for file in ("index.html", "app.js", "app.css", "mark.svg")
        )
        env = (
            Path(sys.prefix).name == "PORTAL"
            and (Path(sys.prefix) / "conda-meta/history").is_file()
        )
        print(
            f"{settings.MODE} · PORTAL {env} · Python {platform.python_version()} · {platform.machine()} · UI {web}"
        )
        print(f"{api.URL}/ · 실험 {len(data['experiments'])} · 색인 경고 {len(data['issues'])}")
        return int(not web or not env or bool(data["issues"]))
    from app import service

    if action == "_serve":
        return service.serve(args.token)
    return service.control(action)


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s %(message)s")
    sys.exit(main())
