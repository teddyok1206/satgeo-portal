"""Tests for P0 project planning: schema, CLI --from-plan, private API, graph and rollback."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
import yaml
from jsonschema import Draft202012Validator

from app import api, browse, contract, index, planning

BASE = Path(__file__).resolve().parents[1]


def _cli(*args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(BASE / "main.py"), *(str(a) for a in args)],
        cwd=BASE,
        capture_output=True,
        text=True,
    )


def _init_project(root: Path, pid: str, title: str, series: str = "DEMO") -> Path:
    project = root / "projects" / pid
    assert _cli("init-project", project, "--title", title).returncode == 0
    assert _cli("init-series", project / "series" / series, "--title", series).returncode == 0
    return project


def _write_yaml(path: Path, data: dict) -> None:
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def test_end_to_end_dataset_and_product_planning_flow(tmp_path: Path) -> None:
    """Dataset-only, product-based, plan-only and literature-only studies all work end to end."""
    lab = tmp_path.resolve()

    # 1) Dataset study with root report, PPTX, PDF, supersedes chain, --from-plan and publication.
    ds_proj = _init_project(lab, "ds-study", "합성 데이터셋 연구", "DS")
    (ds_proj / "root-report.md").write_text(
        "# 루트 보고서\n\n비공개미팅본문_INTERNAL_MEETING_TEXT", encoding="utf-8"
    )
    (ds_proj / "slides.pptx").write_bytes(b"PK\x03\x04fake-pptx")
    (ds_proj / "spec.pdf").write_bytes(b"%PDF-1.4\nfake")
    _write_yaml(
        ds_proj / "planning.yaml",
        {
            "schema_version": 1,
            "project_id": "ds-study",
            "items": [
                {
                    "id": "I-001",
                    "type": "dataset",
                    "title": "합성 표본 데이터",
                    "status": "selected",
                    "dataset_id": "samples-v1",
                    "reason": "비공개이유_DS_REASON",
                    "checked_at": "2026-12-01",
                    "sources": ["https://example.invalid/samples-v1"],
                }
            ],
            "decisions": [
                {
                    "id": "D-001",
                    "title": "초기 방식 검토",
                    "status": "superseded",
                    "decided_at": "2026-12-01",
                    "reason": "비공개초기이유",
                    "items": ["I-001"],
                },
                {
                    "id": "D-002",
                    "title": "집계 방식을 먼저 비교한다",
                    "status": "decided",
                    "decided_at": "2026-12-02",
                    "reason": "비공개확정이유_DEC_REASON",
                    "items": ["I-001"],
                    "supersedes": "D-001",
                    "documents": ["root-report.md", "slides.pptx", "spec.pdf"],
                },
            ],
            "plans": [
                {
                    "id": "P-001",
                    "title": "집계 방식 비교",
                    "status": "ready",
                    "decisions": ["D-002"],
                    "series_id": "DS",
                    "objective": "두 집계 방식의 오차를 비교한다",
                    "hypothesis": "가중 평균이 MAE를 줄인다",
                    "criteria": [
                        {
                            "metric": "mae",
                            "unit": "m",
                            "condition": "samples-v1 / all",
                            "direction": "min",
                            "target": 1.5,
                        }
                    ],
                }
            ],
        },
    )
    assert _cli("validate-planning", ds_proj).returncode == 0

    alloc = _cli(
        "allocate-experiment",
        ds_proj,
        "--series-id",
        "DS",
        "--slug",
        "agg-compare",
        "--title",
        "집계 방식 비교 실험",
        "--from-plan",
        "P-001",
    )
    assert alloc.returncode == 0, alloc.stderr
    exp_dir = ds_proj / "experiments" / alloc.stdout.strip()
    exp_yaml = contract.read_record(exp_dir, "experiment.yaml")
    assert exp_yaml["objective"] == "두 집계 방식의 오차를 비교한다"
    assert exp_yaml["hypothesis"] == "가중 평균이 MAE를 줄인다"
    assert exp_yaml["relations"] == [
        {"type": "derived_from", "target_kind": "plan", "target_id": "P-001"}
    ]
    assert exp_yaml["plan_snapshot"]["plan_id"] == "P-001"
    assert exp_yaml["plan_snapshot"]["fingerprint_version"] == 1
    assert len(exp_yaml["plan_snapshot"]["plan_sha256"]) == 64
    assert exp_yaml["plan_snapshot"]["criteria"][0]["metric"] == "mae"
    assert "datasets" not in exp_yaml  # Never auto-populated from planning

    # Add run + artifact + publication to verify Publication -> Artifact -> Run -> Experiment -> Plan -> Decision.
    run_dir = exp_dir / "runs" / "r01"
    assert _cli("init-run", run_dir).returncode == 0
    assert _cli("add-dataset", run_dir, "samples-v1").returncode == 0
    assert _cli("set-status", run_dir, "running", "--expected", "planned").returncode == 0
    (run_dir / "fig.txt").write_text("figure-data", encoding="utf-8")
    assert (
        _cli(
            "add-artifact", run_dir, "fig.txt", "--artifact-id", "fig-1", "--kind", "figure"
        ).returncode
        == 0
    )
    assert _cli("set-status", run_dir, "completed", "--expected", "running").returncode == 0
    assert _cli("validate", exp_dir).returncode == 0
    _write_yaml(
        ds_proj / "publications.yaml",
        {
            "schema_version": 1,
            "publications": [
                {
                    "id": "paper-1",
                    "kind": "manuscript",
                    "title": "합성 논문",
                    "sources": [
                        {
                            "source_id": "fig1",
                            "figure": "Fig. 1",
                            "experiment_id": "DS-001",
                            "run_id": "r01",
                            "artifact_id": "fig-1",
                        }
                    ],
                }
            ],
        },
    )

    # 2) Product study with private fields (price/power) and null values.
    prod_proj = _init_project(lab, "prod-study", "합성 제품 연구", "PR")
    _write_yaml(
        prod_proj / "planning.yaml",
        {
            "schema_version": 1,
            "project_id": "prod-study",
            "items": [
                {
                    "id": "I-001",
                    "type": "product",
                    "title": "연산 장치 후보 A",
                    "status": "candidate",
                    "checked_at": None,
                    "fields": {"price": "비공개가격_9900USD", "power": None},
                    "sources": [{"label": "벤더 시트", "url": "https://vendor.invalid/spec"}],
                }
            ],
            "plans": [
                {
                    "id": "P-001",
                    "title": "전력 벤치마크",
                    "status": "ready",
                    "series_id": "PR",
                    "objective": "소비 전력 측정",
                }
            ],
        },
    )
    assert _cli("validate-planning", prod_proj).returncode == 0

    # 3) Plan-only project (no items, no decisions).
    plan_only = _init_project(lab, "plan-only", "계획 단독 연구", "PL")
    _write_yaml(
        plan_only / "planning.yaml",
        {
            "schema_version": 1,
            "project_id": "plan-only",
            "plans": [{"id": "P-001", "title": "바로 실험", "status": "ready"}],
        },
    )
    assert _cli("validate-planning", plan_only).returncode == 0

    # 4) Literature-only project.
    lit_proj = _init_project(lab, "lit-only", "문헌 조사 연구", "LT")
    _write_yaml(
        lit_proj / "planning.yaml",
        {
            "schema_version": 1,
            "project_id": "lit-only",
            "items": [
                {
                    "id": "I-001",
                    "type": "literature",
                    "title": "선행 연구 A",
                    "status": "selected",
                }
            ],
        },
    )
    assert _cli("validate-planning", lit_proj).returncode == 0

    # 5) Plain project without planning.yaml (must be unchanged).
    _init_project(lab, "plain-proj", "일반 연구", "GN")

    catalog = index.build(lab)
    raw_catalog = json.dumps(catalog, ensure_ascii=False)

    # Privacy guarantee: rationale, price, URLs, meeting text never appear in catalog or search.
    for secret_text in (
        "비공개미팅본문_INTERNAL_MEETING_TEXT",
        "비공개이유_DS_REASON",
        "비공개확정이유_DEC_REASON",
        "비공개가격_9900USD",
        "https://example.invalid/samples-v1",
        "https://vendor.invalid/spec",
    ):
        assert secret_text not in raw_catalog
        assert browse.search(catalog, secret_text, "", 0, 10)["total"] == 0

    # Plain project remains untouched.
    plain = next(p for p in catalog["projects"] if p["id"] == "plain-proj")
    assert "planning" not in plain and "planning_summary" not in plain

    # Project-scoped node IDs prevent cross-project P-001 collisions.
    node_ids = {n["id"] for n in catalog["graph"]["nodes"]}
    assert "plan:ds-study/P-001" in node_ids
    assert "plan:prod-study/P-001" in node_ids
    assert "plan:plan-only/P-001" in node_ids
    assert "decision:ds-study/D-002" in node_ids
    assert "decision:ds-study/D-001" in node_ids

    # Planning edges are tagged as evidence="planning"; provenance reaches decision from publication.
    edges = catalog["graph"]["edges"]
    assert any(
        e["source"] == "experiment:ds-study/DS-001"
        and e["target"] == "plan:ds-study/P-001"
        and e["evidence"] == "planning"
        for e in edges
    )
    assert any(
        e["source"] == "plan:ds-study/P-001"
        and e["target"] == "decision:ds-study/D-002"
        and e["evidence"] == "planning"
        for e in edges
    )
    assert any(
        e["source"] == "decision:ds-study/D-002"
        and e["target"] == "decision:ds-study/D-001"
        and e["evidence"] == "planning"
        for e in edges
    )
    assert any(
        e["source"].startswith("figure:manuscript:ds-study/paper-1/")
        and e["evidence"] == "publications.yaml"
        for e in edges
    )

    # HTTP on-demand APIs (detail + root md preview + PPTX/PDF non-previewable).
    cache = lab / "catalog-cache.json"
    index.publish(cache, catalog)
    app = api.create_app(root=lab, cache=cache, registry_dir=None)

    async def _check_http() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:18787"
        ) as client:
            # Missing required header is rejected.
            assert (await client.get("/api/project-planning/ds-study")).status_code == 403
            res = await client.get(
                "/api/project-planning/ds-study", headers={"X-Portal-Planning": "read"}
            )
            assert res.status_code == 200
            detail = res.json()
            assert detail["plans"][0]["experiments"][0]["experiment_id"] == "DS-001"
            assert detail["plans"][0]["progress"] == {"planned": 1}
            docs = {d["path"]: d for d in detail["decisions"][1]["documents"]}
            assert docs["root-report.md"]["previewable"] is True
            assert docs["slides.pptx"]["previewable"] is False
            assert docs["slides.pptx"]["note"] == "미리보기 없음"
            assert docs["spec.pdf"]["previewable"] is False

            # Open root markdown report by ID only.
            md_res = await client.get(
                f"/api/project-planning/ds-study/documents/{docs['root-report.md']['id']}",
                headers={"X-Portal-Planning": "read"},
            )
            assert md_res.status_code == 200
            assert "비공개미팅본문_INTERNAL_MEETING_TEXT" in md_res.json()["text"]

            # PPTX returns previewable=False without error.
            pptx_res = await client.get(
                f"/api/project-planning/ds-study/documents/{docs['slides.pptx']['id']}",
                headers={"X-Portal-Planning": "read"},
            )
            assert pptx_res.status_code == 200
            assert pptx_res.json()["previewable"] is False
            assert pptx_res.json()["text"] is None

            # Literature-only project detail works.
            lit_res = await client.get(
                "/api/project-planning/lit-only", headers={"X-Portal-Planning": "read"}
            )
            assert lit_res.status_code == 200
            assert lit_res.json()["items"][0]["type"] == "literature"

            # Plain project without planning.yaml returns 404.
            assert (
                await client.get(
                    "/api/project-planning/plain-proj", headers={"X-Portal-Planning": "read"}
                )
            ).status_code == 404

    asyncio.run(_check_http())


def test_plan_fingerprint_ignores_status_and_title_but_detects_criteria_change(
    tmp_path: Path,
) -> None:
    lab = tmp_path.resolve()
    proj = _init_project(lab, "fp-study", "지문 시험", "FP")
    plan_doc = {
        "schema_version": 1,
        "project_id": "fp-study",
        "plans": [
            {
                "id": "P-001",
                "title": "원래 제목",
                "status": "ready",
                "series_id": "FP",
                "objective": "기준 측정",
                "hypothesis": None,
                "criteria": [
                    {
                        "metric": "rmse",
                        "unit": "m",
                        "condition": "all",
                        "direction": "min",
                        "target": 2.0,
                    }
                ],
            }
        ],
    }
    _write_yaml(proj / "planning.yaml", plan_doc)
    alloc = _cli(
        "allocate-experiment",
        proj,
        "--series-id",
        "FP",
        "--slug",
        "base",
        "--title",
        "기본 실험",
        "--from-plan",
        "P-001",
    )
    assert alloc.returncode == 0
    exp_file = proj / "experiments" / alloc.stdout.strip() / "experiment.yaml"
    original_bytes = exp_file.read_bytes()

    # Change status and title only -> no plan_changed flag.
    plan_doc["plans"][0]["title"] = "바뀐 제목"
    plan_doc["plans"][0]["status"] = "draft"
    _write_yaml(proj / "planning.yaml", plan_doc)
    cat1 = index.build(lab)
    exp1 = cat1["experiments"][0]
    assert not exp1.get("plan_changed")
    assert exp_file.read_bytes() == original_bytes

    # Change criteria -> plan_changed is True, existing experiment file untouched.
    plan_doc["plans"][0]["criteria"][0]["target"] = 1.0
    _write_yaml(proj / "planning.yaml", plan_doc)
    cat2 = index.build(lab)
    exp2 = cat2["experiments"][0]
    assert exp2.get("plan_changed") is True
    assert exp_file.read_bytes() == original_bytes


def test_from_plan_rejects_draft_dropped_and_mismatched_series_without_consuming_id(
    tmp_path: Path,
) -> None:
    lab = tmp_path.resolve()
    proj = _init_project(lab, "gate-study", "할당 차단 시험", "GT")
    _write_yaml(
        proj / "planning.yaml",
        {
            "schema_version": 1,
            "project_id": "gate-study",
            "plans": [
                {"id": "P-DRAFT", "title": "초안", "status": "draft", "series_id": "GT"},
                {"id": "P-DROP", "title": "중단", "status": "dropped", "series_id": "GT"},
                {"id": "P-OTHER", "title": "타 시리즈", "status": "ready", "series_id": "OTHER"},
                {"id": "P-OK", "title": "준비됨", "status": "ready", "series_id": "GT"},
            ],
        },
    )
    for plan_id in ("P-DRAFT", "P-DROP", "P-OTHER", "P-MISSING"):
        res = _cli(
            "allocate-experiment",
            proj,
            "--series-id",
            "GT",
            "--slug",
            "blocked",
            "--title",
            "차단돼야 함",
            "--from-plan",
            plan_id,
        )
        assert res.returncode == 2

    # Ledger must still allocate GT-001 (no number consumed by rejected attempts).
    nxt = _cli("next-id", proj, "--series-id", "GT")
    assert nxt.returncode == 0
    assert nxt.stdout.strip() == "GT-001"
    ok = _cli(
        "allocate-experiment",
        proj,
        "--series-id",
        "GT",
        "--slug",
        "ok",
        "--title",
        "정상 생성",
        "--from-plan",
        "P-OK",
    )
    assert ok.returncode == 0
    assert ok.stdout.strip() == "GT-001_ok"


def test_invalid_references_cycles_and_forbidden_documents_isolated(tmp_path: Path) -> None:
    lab = tmp_path.resolve()
    bad = _init_project(lab, "bad-plan", "오류 격리 시험", "BP")
    good = _init_project(lab, "good-proj", "정상 프로젝트", "GP")
    assert (
        _cli(
            "allocate-experiment", good, "--series-id", "GP", "--slug", "ok", "--title", "정상"
        ).returncode
        == 0
    )
    (bad / "frame.md").write_text("# 원고", encoding="utf-8")
    _write_yaml(
        bad / "planning.yaml",
        {
            "schema_version": 1,
            "project_id": "bad-plan",
            "decisions": [
                {
                    "id": "D-001",
                    "title": "순환 1",
                    "status": "decided",
                    "supersedes": "D-002",
                    "items": ["I-MISSING"],
                    "documents": ["frame.md"],
                },
                {
                    "id": "D-002",
                    "title": "순환 2",
                    "status": "decided",
                    "supersedes": "D-001",
                },
            ],
            "plans": [
                {
                    "id": "P-001",
                    "title": "없는 결정 참조",
                    "status": "ready",
                    "decisions": ["D-999"],
                }
            ],
        },
    )
    # Strict CLI validation fails.
    assert _cli("validate-planning", bad).returncode == 2
    with pytest.raises(ValueError):
        planning.load(bad, strict=True)

    # Catalog indexing isolates broken links and records issues while keeping other projects intact.
    catalog = index.build(lab)
    assert any("순환 참조" in msg for msg in catalog["issues"])
    assert any("없는 조사 항목" in msg for msg in catalog["issues"])
    assert any("허용되지 않는 문서 경로" in msg for msg in catalog["issues"])
    assert any("없는 결정 참조" in msg for msg in catalog["issues"])
    assert any(e["key"] == "good-proj/GP-001" for e in catalog["experiments"])
    # Cycle edges are not connected in graph.
    assert not any(
        e["source"] == "decision:bad-plan/D-001" and e["target"] == "decision:bad-plan/D-002"
        for e in catalog["graph"]["edges"]
    )


def test_rollback_to_older_portal_isolates_new_plan_experiments_only(tmp_path: Path) -> None:
    """When rolled back to 989447b schema, only plan-linked experiments fail; legacy ones stay."""
    lab = tmp_path.resolve()
    proj = _init_project(lab, "rb-study", "롤백 호환성 시험", "RB")
    _write_yaml(
        proj / "planning.yaml",
        {
            "schema_version": 1,
            "project_id": "rb-study",
            "plans": [{"id": "P-001", "title": "계획", "status": "ready", "series_id": "RB"}],
        },
    )
    legacy_res = _cli(
        "allocate-experiment", proj, "--series-id", "RB", "--slug", "legacy", "--title", "기존 방식"
    )
    plan_res = _cli(
        "allocate-experiment",
        proj,
        "--series-id",
        "RB",
        "--slug",
        "from-plan",
        "--title",
        "계획 기반",
        "--from-plan",
        "P-001",
    )
    assert legacy_res.returncode == 0 and plan_res.returncode == 0

    # Load the pre-P0 experiment schema directly from origin/main (989447b).
    old_schema_raw = subprocess.check_output(
        ["git", "-C", str(BASE), "show", "origin/main:schemas/experiment.schema.json"], text=True
    )
    old_validator = Draft202012Validator(json.loads(old_schema_raw))

    legacy_rec = contract.read_record(
        proj / "experiments" / legacy_res.stdout.strip(), "experiment.yaml"
    )
    plan_rec = contract.read_record(
        proj / "experiments" / plan_res.stdout.strip(), "experiment.yaml"
    )
    assert old_validator.is_valid(legacy_rec) is True
    assert old_validator.is_valid(plan_rec) is False


def test_planning_etag_updates_on_experiment_status_and_document_changes(tmp_path: Path) -> None:
    """ETag must change when linked experiment status or declared document presence changes."""
    lab = tmp_path.resolve()
    proj = _init_project(lab, "etag-study", "ETag 갱신 시험", "ET")
    _write_yaml(
        proj / "planning.yaml",
        {
            "schema_version": 1,
            "project_id": "etag-study",
            "decisions": [
                {
                    "id": "D-001",
                    "title": "문서 갱신 확인",
                    "status": "decided",
                    "documents": ["notes.md"],
                }
            ],
            "plans": [
                {
                    "id": "P-001",
                    "title": "상태 갱신 확인",
                    "status": "ready",
                    "series_id": "ET",
                    "decisions": ["D-001"],
                }
            ],
        },
    )
    alloc = _cli(
        "allocate-experiment",
        proj,
        "--series-id",
        "ET",
        "--slug",
        "live",
        "--title",
        "상태 실험",
        "--from-plan",
        "P-001",
    )
    assert alloc.returncode == 0
    exp_dir = proj / "experiments" / alloc.stdout.strip()
    cache = lab / "etag-cache.json"
    index.publish(cache, index.build(lab))
    app = api.create_app(root=lab, cache=cache, registry_dir=None)

    async def _check() -> None:
        headers = {"X-Portal-Planning": "read"}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:18787"
        ) as client:
            r1 = await client.get("/api/project-planning/etag-study", headers=headers)
            assert r1.status_code == 200
            etag1 = r1.headers["etag"]
            assert r1.json()["plans"][0]["experiments"][0]["status"] == "planned"
            assert r1.json()["decisions"][0]["documents"][0]["exists"] is False

            # Same state -> 304.
            r304 = await client.get(
                "/api/project-planning/etag-study", headers={**headers, "If-None-Match": etag1}
            )
            assert r304.status_code == 304

            # Change experiment status only (planning.yaml untouched) -> ETag changes, 200 returned.
            assert _cli("set-status", exp_dir, "running", "--expected", "planned").returncode == 0
            index.publish(cache, index.build(lab))
            r2 = await client.get(
                "/api/project-planning/etag-study", headers={**headers, "If-None-Match": etag1}
            )
            assert r2.status_code == 200
            etag2 = r2.headers["etag"]
            assert etag2 != etag1
            assert r2.json()["plans"][0]["experiments"][0]["status"] == "running"
            assert r2.json()["plans"][0]["progress"] == {"running": 1}

            # Add declared document (planning.yaml untouched) -> ETag changes, exists=True.
            (proj / "notes.md").write_text("# 추가된 문서\n", encoding="utf-8")
            r3 = await client.get(
                "/api/project-planning/etag-study", headers={**headers, "If-None-Match": etag2}
            )
            assert r3.status_code == 200
            etag3 = r3.headers["etag"]
            assert etag3 != etag2
            assert r3.json()["decisions"][0]["documents"][0]["exists"] is True
            assert r3.json()["decisions"][0]["documents"][0]["previewable"] is True

            # Delete declared document -> ETag changes, exists=False.
            (proj / "notes.md").unlink()
            r4 = await client.get(
                "/api/project-planning/etag-study", headers={**headers, "If-None-Match": etag3}
            )
            assert r4.status_code == 200
            assert r4.headers["etag"] != etag3
            assert r4.json()["decisions"][0]["documents"][0]["exists"] is False
            assert r4.json()["decisions"][0]["documents"][0]["note"] == "파일 없음"

    asyncio.run(_check())


def test_signed_url_document_blocked_with_line_number_and_no_value_leak(tmp_path: Path) -> None:
    """Documents containing signed URLs are blocked with line number, never leaking the value."""
    lab = tmp_path.resolve()
    proj = _init_project(lab, "signed-study", "서명 URL 차단 시험", "SG")
    signed_val = "SIG_VALUE_NEVER_LEAK_98765"
    (proj / "meeting.md").write_text(
        "# 미팅 노트\n\n다운로드: https://storage.example.invalid/obj?Signature="
        + signed_val
        + "&Expires=9999999999\n",
        encoding="utf-8",
    )
    _write_yaml(
        proj / "planning.yaml",
        {
            "schema_version": 1,
            "project_id": "signed-study",
            "decisions": [
                {
                    "id": "D-001",
                    "title": "서명 URL 포함 문서",
                    "status": "decided",
                    "documents": ["meeting.md"],
                }
            ],
        },
    )
    cache = lab / "signed-cache.json"
    index.publish(cache, index.build(lab))
    app = api.create_app(root=lab, cache=cache, registry_dir=None)

    async def _check() -> None:
        headers = {"X-Portal-Planning": "read"}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:18787"
        ) as client:
            detail = (
                await client.get("/api/project-planning/signed-study", headers=headers)
            ).json()
            doc_id = detail["decisions"][0]["documents"][0]["id"]
            res = await client.get(
                f"/api/project-planning/signed-study/documents/{doc_id}", headers=headers
            )
            assert res.status_code == 403
            msg = res.json()["detail"]
            assert "서명된 URL" in msg
            assert "줄 3" in msg
            assert signed_val not in msg
            assert "storage.example.invalid" not in msg

    asyncio.run(_check())
