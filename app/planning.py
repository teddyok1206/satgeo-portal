"""Read-only project planning declarations (items, decisions, plans) with private detail isolation.

Planning files are optional, non-evidence research context. Catalog snapshots retain only
allowlisted IDs, titles, kinds, statuses and explicit links; rationale, spec fields, sources
and linked document contents are read on demand only.
"""

import hashlib
import json
import re
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from app import contract, safe

Record = dict[str, Any]
NAME = "planning.yaml"
FINGERPRINT_VERSION = 1
DOC_LIMIT = 512 * 1024
PREVIEW_TYPES = {".md", ".txt", ".csv", ".json", ".yaml", ".yml"}
OFFICE = {".pptx", ".ppt", ".docx", ".doc", ".xlsx", ".xls", ".hwp", ".hwpx"}
OFFICE |= {".odp", ".odt", ".ods"}
# Formats that only display content. Web pages, macro formats, scripts and applications are out.
OPEN_SUFFIXES = OFFICE | {".pdf", ".md", ".txt", ".csv", ".tsv", ".bib", ".ris"}
OPEN_SUFFIXES |= {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".dwg", ".dxf", ".step", ".stp"}
# Identity, payment and account papers are often filed beside product documents. Ordinary title
# words such as "shadow" stay allowed because the portal never reads the document body.
PRIVATE_NAME = re.compile(
    r"password|passwd|passphrase|credential|secret|api[_-]?key|private[_-]?key|id_rsa|id_ed25519|"
    r"신분증|주민등록|여권|통장|계좌|카드정보|카드결제|자동결제|사업자등록증|이수증|서명",
    re.I,
)
DOCUMENT_SUFFIXES = safe.SUFFIXES | OPEN_SUFFIXES | {".key"}
SIGNED_URL = re.compile(
    r"https?://[^\s]*[?&](?:x-amz-signature|x-amz-security-token|x-amz-credential|"
    r"x-goog-signature|x-goog-credential|signature|sig|policy|key-pair-id|sas)=",
    re.I,
)
SCHEMA = Path(__file__).resolve().parents[1] / "schemas/planning.schema.json"
VALIDATOR = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))


def document_id(relative: str) -> str:
    return hashlib.sha256(relative.encode("utf-8")).hexdigest()[:16]


def _allowed_document(path: str) -> bool:
    """Allow safe project-relative paths (including root files and PPTX/PDF), blocking frame.md."""
    try:
        names = safe.parts(path)
    except ValueError:
        return False
    if len(names) == 1 and names[0].casefold() == "frame.md":
        return False
    if re.search(r"(^|/)logs?(/|$)", path, re.I) or safe.BLOCKED.search(path):
        return False
    return Path(path).suffix.lower() in DOCUMENT_SUFFIXES


def openable(path: str) -> bool:
    """Return whether a project-relative document may be opened in its default application."""
    try:
        names = safe.parts(path)
    except ValueError:
        return False
    return (
        names[-1].casefold() != "frame.md"
        and not PRIVATE_NAME.search(unicodedata.normalize("NFC", path))
        and Path(path).suffix.lower() in OPEN_SUFFIXES
    )


def declared_documents(parsed: Record) -> list[str]:
    """Return every document path declared by decisions and research items."""
    return [
        *(path for d in parsed.get("decisions", []) for path in d["documents"]),
        *(path for it in parsed.get("items", []) for path in it.get("files", [])),
    ]


def _valid_documents(paths: list[str], owner: str, strict: bool, issues: list[str]) -> list[str]:
    valid: list[str] = []
    for path in paths:
        if _allowed_document(path):
            valid.append(path)
            continue
        msg = f"{owner} · 허용되지 않는 문서 경로({safe.redact(path)})"
        if strict:
            raise ValueError(msg)
        issues.append(msg)
    return valid


def _supersedes_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return list(value)
    return []


def _normalize_criterion(criterion: Record) -> Record:
    return {
        "metric": criterion["metric"],
        "unit": criterion.get("unit"),
        "condition": criterion.get("condition"),
        "direction": criterion.get("direction"),
        "target": criterion.get("target"),
    }


def plan_fingerprint(plan: Record) -> tuple[str, int]:
    """Compute canonical SHA-256 over objective, hypothesis, criteria and decisions only."""
    payload = {
        "version": FINGERPRINT_VERSION,
        "objective": plan.get("objective"),
        "hypothesis": plan.get("hypothesis"),
        "criteria": [_normalize_criterion(c) for c in plan.get("criteria", [])],
        "decisions": sorted(set(plan.get("decisions", []))),
    }
    encoded = json.dumps(
        payload, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest(), FINGERPRINT_VERSION


def _check_unique(rows: list[Record], label: str) -> dict[str, Record]:
    by_id: dict[str, Record] = {}
    seen: set[str] = set()
    for row in rows:
        key = row["id"].casefold()
        if key in seen:
            raise ValueError(f"{label} ID 중복: {row['id']}")
        seen.add(key)
        by_id[row["id"]] = row
    return by_id


def _has_cycle(start: str, edges: dict[str, list[str]]) -> bool:
    visiting: set[str] = set()
    visited: set[str] = set()

    def dfs(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        for nxt in edges.get(node, []):
            if nxt in edges and dfs(nxt):
                return True
        visiting.remove(node)
        visited.add(node)
        return False

    return dfs(start)


def _load_raw(folder: Path) -> tuple[Record, str, str]:
    raw = safe.read_bytes(folder, NAME, contract.MAX_BYTES)
    info = safe.file_info(folder, NAME)
    data = contract.parse_record(raw, NAME)
    if (
        type(data.get("schema_version")) is not int
        or not VALIDATOR.is_valid(data)
        or safe.clean(data) != data
    ):
        raise ValueError("planning.yaml 규격 또는 민감 정보 제한을 확인하세요.")
    if data["project_id"] != folder.name:
        raise ValueError("planning.yaml의 project_id가 프로젝트 폴더명과 다릅니다.")
    mark = f"{info.st_dev}:{info.st_ino}:{info.st_mode}:{info.st_mtime_ns}:".encode()
    revision = hashlib.sha256(mark + raw).hexdigest()
    modified = datetime.fromtimestamp(info.st_mtime, UTC).isoformat()
    return data, revision, modified


def load(folder: Path, *, strict: bool = False) -> tuple[Record, list[str]]:
    """Parse planning.yaml and validate internal references, cycles and document paths.

    In strict mode (CLI validate-planning / allocate-experiment --from-plan), any invalid
    reference or cycle raises ValueError. In catalog mode (strict=False), broken links are
    dropped and recorded in issues without hiding unrelated entries.
    """
    data, revision, modified = _load_raw(folder)
    pid = data["project_id"]
    issues: list[str] = []

    raw_items: list[Record] = list(data.get("items", []))
    raw_decisions: list[Record] = list(data.get("decisions", []))
    raw_plans: list[Record] = list(data.get("plans", []))

    items_by_id = _check_unique(raw_items, "조사 항목")
    decisions_by_id = _check_unique(raw_decisions, "결정")
    _check_unique(raw_plans, "계획")

    clean_items = [
        dict(it, files=_valid_documents(it["files"], f"{pid}/{it['id']}", strict, issues))
        if "files" in it
        else it
        for it in raw_items
    ]

    # Build supersedes adjacency for cycle detection.
    sup_edges: dict[str, list[str]] = {
        d["id"]: _supersedes_list(d.get("supersedes")) for d in raw_decisions
    }
    clean_decisions: list[Record] = []
    for d in raw_decisions:
        did = d["id"]
        valid_items: list[str] = []
        for iid in d.get("items", []):
            if iid not in items_by_id:
                msg = f"{pid}/{did} · 없는 조사 항목 참조({iid})"
                if strict:
                    raise ValueError(msg)
                issues.append(msg)
            else:
                valid_items.append(iid)

        valid_sup: list[str] = []
        for sid in sup_edges[did]:
            if sid == did:
                msg = f"{pid}/{did} · 결정 자기참조({sid})"
                if strict:
                    raise ValueError(msg)
                issues.append(msg)
            elif sid not in decisions_by_id:
                msg = f"{pid}/{did} · 없는 이전 결정 참조({sid})"
                if strict:
                    raise ValueError(msg)
                issues.append(msg)
            else:
                valid_sup.append(sid)

        if valid_sup and _has_cycle(did, sup_edges):
            msg = f"{pid}/{did} · 결정 변경 이력 순환 참조"
            if strict:
                raise ValueError(msg)
            issues.append(msg)
            valid_sup = []

        valid_docs = _valid_documents(d.get("documents", []), f"{pid}/{did}", strict, issues)
        entry = dict(d, items=valid_items, supersedes=valid_sup, documents=valid_docs)
        clean_decisions.append(entry)

    clean_plans: list[Record] = []
    for p in raw_plans:
        plid = p["id"]
        valid_decs: list[str] = []
        for did in p.get("decisions", []):
            if did not in decisions_by_id:
                msg = f"{pid}/{plid} · 없는 결정 참조({did})"
                if strict:
                    raise ValueError(msg)
                issues.append(msg)
            else:
                valid_decs.append(did)
        entry = dict(p, decisions=valid_decs)
        digest, version = plan_fingerprint(entry)
        entry["plan_sha256"] = digest
        entry["fingerprint_version"] = version
        clean_plans.append(entry)

    parsed = {
        "schema_version": data["schema_version"],
        "project_id": pid,
        "revision": revision,
        "modified": modified,
        "items": clean_items,
        "decisions": clean_decisions,
        "plans": clean_plans,
    }
    return parsed, issues


def catalog_summary(parsed: Record) -> Record:
    """Allowlist-only projection for catalog JSON and search. Never include rationale or sources."""
    return {
        "items": [
            {
                "id": it["id"],
                "type": it["type"],
                "title": it["title"],
                "status": it["status"],
                **({"dataset_id": it["dataset_id"]} if it.get("dataset_id") else {}),
            }
            for it in parsed["items"]
        ],
        "decisions": [
            {
                "id": d["id"],
                "title": d["title"],
                "status": d["status"],
                **({"decided_at": d["decided_at"]} if d.get("decided_at") else {}),
                "items": list(d["items"]),
                "supersedes": list(d["supersedes"]),
            }
            for d in parsed["decisions"]
        ],
        "plans": [
            {
                "id": p["id"],
                "title": p["title"],
                "status": p["status"],
                **({"series_id": p["series_id"]} if p.get("series_id") else {}),
                **({"system_id": p["system_id"]} if p.get("system_id") else {}),
                "decisions": list(p["decisions"]),
                "plan_sha256": p["plan_sha256"],
                "fingerprint_version": p["fingerprint_version"],
            }
            for p in parsed["plans"]
        ],
    }


def _describe_document(folder: Path, relative: str) -> Record:
    name = Path(relative).name
    suffix = Path(relative).suffix.lower()
    previewable = suffix in PREVIEW_TYPES
    exists = False
    size = 0
    try:
        info = safe.file_info(folder, relative)
        exists = True
        size = info.st_size
    except (OSError, ValueError):
        exists = False
    record: Record = {
        "id": document_id(relative),
        "title": name,
        "path": relative,
        "previewable": previewable and exists,
        "exists": exists,
        "openable": exists and openable(relative),
    }
    if exists:
        record["size"] = size
    if not exists:
        record["note"] = "파일 없음"
    elif not previewable:
        record["note"] = "미리보기 없음"
    return record


def read_detail(folder: Path, experiments: list[Record]) -> Record:
    """On-demand full planning payload for the project Planning tab (never persisted in catalog)."""
    parsed, issues = load(folder, strict=False)
    pid = parsed["project_id"]

    # Map plan_id -> linked experiments computed from live catalog declarations.
    by_plan: dict[str, list[Record]] = {p["id"]: [] for p in parsed["plans"]}
    for exp in experiments:
        if exp.get("project_id") != pid:
            continue
        linked_ids: set[str] = set()
        snap = exp.get("plan_snapshot")
        if isinstance(snap, dict) and snap.get("plan_id"):
            linked_ids.add(snap["plan_id"])
        for rel in exp.get("relations", []):
            if rel.get("target_kind") == "plan" and rel.get("target_id"):
                linked_ids.add(rel["target_id"])
        for plid in linked_ids:
            if plid in by_plan:
                by_plan[plid].append(
                    {
                        "key": exp["key"],
                        "experiment_id": exp["experiment_id"],
                        "title": exp.get("title", exp["experiment_id"]),
                        "status": exp.get("status", "unknown"),
                        "plan_changed": bool(exp.get("plan_changed")),
                    }
                )

    decisions_out = []
    for d in parsed["decisions"]:
        decisions_out.append(
            {
                "id": d["id"],
                "title": d["title"],
                "status": d["status"],
                "decided_at": d.get("decided_at"),
                "reason": d.get("reason"),
                "items": d["items"],
                "supersedes": d["supersedes"],
                "documents": [_describe_document(folder, path) for path in d["documents"]],
            }
        )

    plans_out = []
    for p in parsed["plans"]:
        linked = by_plan.get(p["id"], [])
        counts: dict[str, int] = {}
        for exp in linked:
            st = exp["status"]
            counts[st] = counts.get(st, 0) + 1
        plans_out.append(
            {
                "id": p["id"],
                "title": p["title"],
                "status": p["status"],
                "decisions": p["decisions"],
                "series_id": p.get("series_id"),
                "system_id": p.get("system_id"),
                "objective": p.get("objective"),
                "hypothesis": p.get("hypothesis"),
                "criteria": [_normalize_criterion(c) for c in p.get("criteria", [])],
                "plan_sha256": p["plan_sha256"],
                "fingerprint_version": p["fingerprint_version"],
                "experiments": linked,
                "progress": counts,
            }
        )

    return {
        "schema_version": parsed["schema_version"],
        "project_id": pid,
        "revision": parsed["revision"],
        "modified": parsed["modified"],
        "items": [
            dict(it, files=[_describe_document(folder, path) for path in it["files"]])
            if "files" in it
            else it
            for it in parsed["items"]
        ],
        "decisions": decisions_out,
        "plans": plans_out,
        "issues": issues,
    }


def read_document(folder: Path, doc_id: str) -> Record:
    """Read a declared planning document by server-assigned ID only (never client paths)."""
    parsed, _ = load(folder, strict=False)
    target = next((p for p in declared_documents(parsed) if document_id(p) == doc_id), None)
    if target is None or not _allowed_document(target):
        raise FileNotFoundError("선언되지 않은 문서입니다.")
    meta = _describe_document(folder, target)
    if not meta["exists"]:
        raise FileNotFoundError("문서 파일을 찾을 수 없습니다.")
    if not meta["previewable"]:
        return {**meta, "text": None}
    raw = safe.read_bytes(folder, target, DOC_LIMIT)
    if b"\x00" in raw:
        return {**meta, "previewable": False, "note": "미리보기 없음", "text": None}
    text = raw.decode("utf-8")
    signed_lines: list[int] = []
    sensitive_lines: list[int] = []
    for idx, line in enumerate(text.splitlines(), 1):
        if SIGNED_URL.search(line):
            signed_lines.append(idx)
        elif safe.redact(line) != line:
            sensitive_lines.append(idx)
    if signed_lines or sensitive_lines or safe.redact(text) != text:
        lines = sorted(set(signed_lines + sensitive_lines))
        loc = (
            f" (줄 {', '.join(str(n) for n in lines[:5])}{' 등' if len(lines) > 5 else ''})"
            if lines
            else ""
        )
        if signed_lines:
            raise ValueError(
                f"서명된 URL 또는 민감 정보 패턴이 감지되어 문서를 차단했습니다{loc}. 걸린 값은 표시하지 않습니다."
            )
        raise ValueError(
            f"민감 정보 또는 개인 경로 패턴이 감지되어 문서를 차단했습니다{loc}. 걸린 값은 표시하지 않습니다."
        )
    return {**meta, "text": text}
