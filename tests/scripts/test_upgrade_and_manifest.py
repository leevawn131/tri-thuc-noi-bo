import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock
import pytest


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ROOT = Path(__file__).resolve().parents[2]
upgrade_mod = _load_module("knowledge_upgrade", ROOT / "scripts" / "knowledge_upgrade.py")
crawl_mod = _load_module("crawl_vinhuni_docs", ROOT / "scripts" / "crawl_vinhuni_docs.py")


def _clean_doc(did: str, **overrides):
    base = {
        "id": did, "status": "INDEXED", "workflow_status": "PUBLISHED",
        "review_status": "APPROVED", "access_scope": "ALL", "version_number": 1,
        "active_index_version": 1, "content_hash": f"h-{did}", "embedding_provider": "ollama",
        "embedding_model": "qwen3-embedding:4b", "embedding_dim": 2560, "validity_mode": "CONFIRMED_NO_EXPIRY",
        "document_code": None, "issued_date": None,
        "effective_from": None, "effective_to": None, "section_count": 2, "ocr_used": False,
        "original_filename": f"{did}.pdf", "mime_type": "application/pdf",
        "minio_bucket": "b", "minio_object_key": f"{did}.pdf", "file_size_bytes": 1000,
    }
    base.update(overrides)
    return base


def _clean_sec(did: str, idx: int = 1, **overrides):
    s = {
        "id": f"s-{did}-{idx}", "stable_section_id": f"s-{did}-{idx}",
        "source_kind": "EXTRACTED_TEXT", "location": f"Trang {idx}",
        "heading": f"Điều {idx}", "content": "Nội dung chuẩn.", "page_number": idx,
        "sheet_name": None, "row_start": None,
    }
    s.update(overrides)
    return s


def _clean_pt(did: str, idx: int = 1, **overrides):
    pl = {
        "source_kind": "EXTRACTED_TEXT", "section_id": f"s-{did}-{idx}",
        "workflow_status": "PUBLISHED", "validity_mode": "CONFIRMED_NO_EXPIRY",
        "access_scope": "ALL", "embedding_provider": "ollama",
        "embedding_model": "qwen3-embedding:4b",
    }
    pl.update(overrides)
    return {"id": f"p-{did}-{idx}", "payload": pl}


def test_classify_667_all_clean_zero_cost():
    counts = {}
    ocr_pages = 0
    embed_chunks = 0
    writes = 0
    for i in range(667):
        did = f"clean-{i:04d}"
        action, _reasons, _flags, _subs, est = upgrade_mod.classify_document(
            _clean_doc(did),
            sections=[_clean_sec(did)],
            qdrant_points=[_clean_pt(did)],
            qdrant_status="ok",
            minio_exists=True,
            has_duplicate_hash=False,
            expected_provider="ollama",
            expected_model="qwen3-embedding:4b",
            expected_dim=2560,
            schema_has_004=True,
            schema_has_005=True,
        )
        counts[action] = counts.get(action, 0) + 1
        ocr_pages += est["pages_to_ocr"]
        embed_chunks += est["chunks_to_embed"]
        writes += est["point_writes"]

    assert counts == {"KEEP_AS_IS": 667}
    assert ocr_pages == 0
    assert embed_chunks == 0
    assert writes == 0


def test_classify_667_single_bad_section_single_page_ocr_and_relations_only():
    # 665 clean, 1 needing single-page OCR (page 3 only), 1 needing RELATIONS_ONLY (0 vector write)
    actions = {}
    for i in range(665):
        did = f"ok-{i:04d}"
        act, *_ = upgrade_mod.classify_document(
            _clean_doc(did), sections=[_clean_sec(did)], qdrant_points=[_clean_pt(did)],
            minio_exists=True, has_duplicate_hash=False, expected_provider="ollama",
            expected_model="qwen3-embedding:4b", schema_has_004=True, schema_has_005=True,
        )
        actions[did] = act

    act_ocr, _r, _f, subs_ocr, est_ocr = upgrade_mod.classify_document(
        _clean_doc("bad-ocr"),
        sections=[_clean_sec("bad-ocr", 1), _clean_sec("bad-ocr", 2), _clean_sec("bad-ocr", 3, content="(cid:1)(cid:2) lỗi font")],
        qdrant_points=[_clean_pt("bad-ocr")],
        minio_exists=True, has_duplicate_hash=False, expected_provider="ollama",
        expected_model="qwen3-embedding:4b", schema_has_004=True, schema_has_005=True,
    )
    assert act_ocr == "OCR_REQUIRED"
    assert est_ocr["pages_to_ocr"] == 1
    assert subs_ocr == ["OCR_PAGES:3"]

    act_rel, _r2, _f2, _s2, est_rel = upgrade_mod.classify_document(
        _clean_doc("rel-only"),
        sections=[_clean_sec("rel-only", content="Căn cứ Quyết định số 100/QĐ-TEST ngày 01/01/2024.")],
        qdrant_points=[_clean_pt("rel-only")],
        minio_exists=True, has_duplicate_hash=False, expected_provider="ollama",
        expected_model="qwen3-embedding:4b", schema_has_004=True, schema_has_005=True,
        scan_relations=True,
    )
    assert act_rel == "RELATIONS_ONLY"
    assert est_rel["point_writes"] == 0
    assert est_rel["chunks_to_embed"] == 0
    assert all(v == "KEEP_AS_IS" for v in actions.values())


def test_classify_500_synthetic_docs_all_buckets_mutually_exclusive():
    docs = []
    for i in range(100):
        did = f"keep-{i}"
        docs.append(("KEEP_AS_IS", _clean_doc(did, embedding_provider="fastembed", embedding_model="minilm", embedding_dim=384), [_clean_sec(did)], [_clean_pt(did, embedding_provider="fastembed", embedding_model="minilm")], True))
    for i in range(150):
        did = f"pay-{i}"
        docs.append(("PAYLOAD_ONLY", _clean_doc(did, review_status="LEGACY_UNVERIFIED", validity_mode="UNKNOWN", embedding_provider="fastembed", embedding_model="minilm", embedding_dim=384), [_clean_sec(did)], [{"id": f"pp-{i}", "payload": {"access_scope": "ALL", "content": "Quy định hợp lệ."}}], True))
    for i in range(40):
        did = f"meta-{i}"
        docs.append(("METADATA_REVIEW_ONLY", _clean_doc(did, review_status="LEGACY_UNVERIFIED", validity_mode="UNKNOWN", effective_from="2020-01-01", effective_to="2027-01-01", embedding_provider="fastembed", embedding_model="minilm", embedding_dim=384), [_clean_sec(did)], [_clean_pt(did, validity_mode="UNKNOWN", embedding_provider="fastembed", embedding_model="minilm")], True))
    for i in range(70):
        did = f"reemb-{i}"
        docs.append(("REEMBED_FROM_SECTIONS", _clean_doc(did, embedding_provider="fastembed", embedding_model="minilm", embedding_dim=384), [_clean_sec(did)], [], True))
    for i in range(50):
        did = f"xls-{i}"
        docs.append(("REEXTRACT_TEXT_ONLY", _clean_doc(did, original_filename=f"bang_{i}.xlsx", embedding_provider="fastembed", embedding_model="minilm", embedding_dim=384), [_clean_sec(did, content="BH-001 | 100", sheet_name="Sheet1", row_start=None)], [], True))
    for i in range(40):
        did = f"ocr-{i}"
        docs.append(("OCR_REQUIRED", _clean_doc(did, status="FAILED", needs_ocr=True), [], [], True))
    for i in range(15):
        did = f"miss-{i}"
        docs.append(("MISSING_SOURCE_MANUAL", _clean_doc(did), [], [], False))
    for i in range(15):
        did = f"job-{i}"
        docs.append(("SKIP_ACTIVE_JOB", _clean_doc(did, status="PROCESSING"), [], [], True))
    for i in range(20):
        did = f"conf-{i}"
        docs.append(("CONFLICT_OR_DUPLICATE", _clean_doc(did, review_status="CONFLICT", validity_mode="CONFLICT", effective_from="2027-06-01", effective_to="2027-05-01"), [_clean_sec(did)], [], True))

    assert len(docs) == 500
    counts = {}
    for expected_bucket, doc, secs, pts, minio_ok in docs:
        action, _reasons, _flags, _subs, _est = upgrade_mod.classify_document(
            doc,
            sections=secs,
            qdrant_points=pts,
            minio_exists=minio_ok,
            has_duplicate_hash=False,
            expected_provider="fastembed",
            expected_model="minilm",
            schema_has_004=True,
        )
        counts[action] = counts.get(action, 0) + 1
        assert action == expected_bucket, f"Doc {doc['id']}: got {action}, expected {expected_bucket}"
    assert sum(counts.values()) == 500


def test_qdrant_error_unknown_and_missing_fingerprint_not_blind_reembed():
    # Qdrant error -> NEEDS_REVIEW (NOT REEMBED_FROM_SECTIONS!)
    act_qerr, _r, flags_q, *_ = upgrade_mod.classify_document(
        _clean_doc("qerr"), sections=[_clean_sec("qerr")], qdrant_points=[],
        qdrant_status="error:timeout", minio_exists=True, has_duplicate_hash=False,
        expected_provider="ollama", expected_model="qwen3-embedding:4b", schema_has_004=True,
    )
    assert act_qerr == "NEEDS_REVIEW"
    assert "QDRANT_UNVERIFIED" in flags_q

    # Missing fingerprint on legacy vector -> flagged UNKNOWN_EMBEDDING_FINGERPRINT, NOT blind re-embed!
    act_fp, _r2, flags_fp, _s2, est_fp = upgrade_mod.classify_document(
        _clean_doc("legacy-fp"), sections=[_clean_sec("legacy-fp")],
        qdrant_points=[_clean_pt("legacy-fp", embedding_provider=None, embedding_model=None)],
        qdrant_status="ok", minio_exists=True, has_duplicate_hash=False,
        expected_provider="ollama", expected_model="qwen3-embedding:4b", schema_has_004=True,
    )
    assert act_fp == "KEEP_AS_IS"
    assert "UNKNOWN_EMBEDDING_FINGERPRINT" in flags_fp
    assert est_fp["chunks_to_embed"] == 0


def test_apply_plan_refuses_missing_backup_empty_allowlist_and_tampered_checksum(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(upgrade_mod, "_git_head_sha", lambda: "a" * 40)
    import hashlib

    def _sha(p: Path) -> str:
        return hashlib.sha256(p.read_bytes()).hexdigest()

    # 1. Missing safety flags
    ns = SimpleNamespace(
        apply=False, plan_file="", backup_manifest="", confirm_env="",
        postgres_dsn="postgresql://u:p@localhost:5432/knowdesk_ai",
    )
    with pytest.raises(SystemExit):
        upgrade_mod.apply_plan(ns)

    # Prepare full valid backup files
    pg_dump = tmp_path / "pg.dump"
    pg_dump.write_bytes(b"PGDMP-binary")
    q_snap = tmp_path / "col.snapshot"
    q_snap.write_bytes(b"QDRANT-binary-snapshot")
    q_json = tmp_path / "qdrant_snapshot.json"
    q_json.write_text('{"result":{"name":"snap"}}', encoding="utf-8")
    minio_tar = tmp_path / "minio.tar.gz"
    minio_tar.write_bytes(b"MINIO-tar-gz")

    valid_manifest = tmp_path / "backup_valid.json"
    valid_manifest.write_text(json.dumps({
        "restore_verified": True,
        "files": [
            {"kind": "postgres_dump", "path": str(pg_dump), "sha256": _sha(pg_dump)},
            {"kind": "qdrant_snapshot", "path": str(q_snap), "sha256": _sha(q_snap)},
            {"kind": "minio_backup", "path": str(minio_tar), "sha256": _sha(minio_tar)},
        ],
    }), encoding="utf-8")

    # Reject .json masquerading as qdrant_snapshot
    bad_q_manifest = tmp_path / "backup_json_snap.json"
    bad_q_manifest.write_text(json.dumps({
        "restore_verified": True,
        "files": [
            {"kind": "postgres_dump", "path": str(pg_dump), "sha256": _sha(pg_dump)},
            {"kind": "qdrant_snapshot", "path": str(q_json), "sha256": _sha(q_json)},
            {"kind": "minio_backup", "path": str(minio_tar), "sha256": _sha(minio_tar)},
        ],
    }), encoding="utf-8")
    with pytest.raises(SystemExit, match="snapshot"):
        upgrade_mod._verify_backup_manifest(str(bad_q_manifest))

    # Reject restore_verified=False
    unverified_manifest = tmp_path / "backup_unverified.json"
    unverified_manifest.write_text(json.dumps({
        "restore_verified": False,
        "files": [
            {"kind": "postgres_dump", "path": str(pg_dump), "sha256": _sha(pg_dump)},
            {"kind": "qdrant_snapshot", "path": str(q_snap), "sha256": _sha(q_snap)},
            {"kind": "minio_backup", "path": str(minio_tar), "sha256": _sha(minio_tar)},
        ],
    }), encoding="utf-8")
    with pytest.raises(SystemExit, match="restore_verified"):
        upgrade_mod._verify_backup_manifest(str(unverified_manifest))

    # 2. Tampered plan checksum
    plan_file = tmp_path / "plan.json"
    head_sha = upgrade_mod._git_head_sha()

    def write_plan(*, commit=head_sha, collection="col_test", tamper=False):
        plan = {
            "git_commit": commit, "config_version": upgrade_mod.CONFIG_VERSION, "apply_allowed": True,
            "target": {"postgres_db": "knowdesk_ai_test", "qdrant_collection": collection},
            "items": [{"document_id": "d1", "primary_action": "PAYLOAD_ONLY", "sub_actions": []}],
        }
        plan["manifest_checksum"] = upgrade_mod._manifest_checksum(plan)
        plan["plan_checksum"] = "BAD_CHECKSUM" if tamper else upgrade_mod._plan_checksum(plan)
        plan_file.write_text(json.dumps(plan), encoding="utf-8")

    write_plan(tamper=True)
    ns_bad = SimpleNamespace(
        apply=True, plan_file=str(plan_file), backup_manifest=str(valid_manifest),
        confirm_env="knowdesk_ai_test", doc_ids="d1", allow_ids_file=None,
        qdrant_collection="col_test",
        postgres_dsn="postgresql://u:p@localhost:15432/knowdesk_ai_test",
    )
    with pytest.raises(SystemExit, match="plan_checksum"):
        upgrade_mod.apply_plan(ns_bad)

    # 3. Stale git_commit plan MUST be refused!
    write_plan(commit="00000000deadbeef")
    with pytest.raises(SystemExit, match="commit"):
        upgrade_mod.apply_plan(ns_bad)

    # 4. Collection mismatch MUST be refused!
    write_plan(collection="other_col")
    with pytest.raises(SystemExit, match="collection"):
        upgrade_mod.apply_plan(ns_bad)

    # 5. Empty allowlist MUST be rejected even with valid plan checksum & matching HEAD
    write_plan()
    ns_empty = SimpleNamespace(**{**vars(ns_bad), "doc_ids": ""})
    with pytest.raises(SystemExit, match="danh sách ID"):
        upgrade_mod.apply_plan(ns_empty)


def test_verify_catches_swapped_ids_minus_one_plus_one(tmp_path: Path, monkeypatch):
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"protected_ids": ["d1", "d2", "d3"]}), encoding="utf-8")

    # Same total count (3), but d2 vanished and d4 appeared!
    monkeypatch.setattr(upgrade_mod, "collect_inventory", lambda _args: {
        "totals": {"documents": 3, "qdrant_points": 3},
        "protected_ids": ["d1", "d3", "d4"],
        "items": [],
        "action_counts": {"KEEP_AS_IS": 3},
        "unverified_components": [],
    })
    res = upgrade_mod.verify_against_baseline(SimpleNamespace(baseline_manifest=str(baseline)))
    assert res["ok"] is False
    assert any("d2" in i for i in res["issues"])
    assert any("d4" in i for i in res["issues"])


def test_offline_manifest_importer_no_network(tmp_path: Path):
    src = tmp_path / "crawl"
    src.mkdir()
    (src / "a.txt").write_text("Văn bản gốc A", encoding="utf-8")
    (src / "a_dup.txt").write_text("Văn bản gốc A", encoding="utf-8")
    (src / "v2.txt").write_text("Văn bản gốc A bản sửa đổi", encoding="utf-8")
    (src / "bad.rar").write_bytes(b"rar")

    manifest = [
        {"folder": "01", "category_code": "c08.03", "article_title": "Quy chế A", "article_url": "https://vinhuni.edu.vn/a", "file_url": "https://vinhuni.edu.vn/a.txt", "filename": "a.txt", "local_path": "a.txt"},
        {"folder": "01", "category_code": "c08.03", "article_title": "Quy chế A", "article_url": "https://vinhuni.edu.vn/a", "file_url": "https://vinhuni.edu.vn/a_dup.txt", "filename": "a_dup.txt", "local_path": "a_dup.txt"},
        {"folder": "01", "category_code": "c08.03", "article_title": "Quy chế A", "article_url": "https://vinhuni.edu.vn/a", "file_url": "https://vinhuni.edu.vn/v2.txt", "filename": "v2.txt", "local_path": "v2.txt"},
        {"folder": "01", "category_code": "c08.03", "article_title": "Tệp nén", "article_url": "https://vinhuni.edu.vn/b", "file_url": "https://vinhuni.edu.vn/bad.rar", "filename": "bad.rar", "local_path": "bad.rar"},
        {"folder": "01", "category_code": "c08.03", "article_title": "Thiếu tệp", "article_url": "https://vinhuni.edu.vn/c", "file_url": "https://vinhuni.edu.vn/miss.pdf", "filename": "miss.pdf", "local_path": "miss.pdf"},
    ]
    manifest_path = src / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    stage_dir = tmp_path / "stage"
    summary = crawl_mod.import_manifest_offline(manifest_path, stage_dir)
    assert summary["total_rows"] == 5
    assert summary["staged_ready"] == 2
    assert summary["duplicate_count"] == 1
    assert summary["potential_versions_count"] == 1
    assert summary["skipped_count"] == 3
    assert all(it["workflow_status"] == "PENDING_REVIEW" for it in summary["staged"])
    assert (stage_dir / "staging_manifest.json").exists()
    assert summary["staged"][0]["file_url"] == "https://vinhuni.edu.vn/a.txt"


def test_ai_summary_missing_section_id_is_keep_as_is_and_circuit_breaker_90pct():
    # AI_SUMMARY point deliberately has section_id=None and stable_section_id="aux:..."
    aux_pt = {
        "id": "p-aux",
        "payload": {
            "source_kind": "AI_SUMMARY",
            "section_id": None,
            "stable_section_id": "aux:doc-1:v1:ai_summary",
            "workflow_status": "PUBLISHED",
            "validity_mode": "CONFIRMED_NO_EXPIRY",
            "access_scope": "ALL",
            "embedding_provider": "ollama",
            "embedding_model": "qwen3-embedding:4b",
        },
    }
    act_ok, _r, flags_ok, _s, est_ok = upgrade_mod.classify_document(
        _clean_doc("doc-1"),
        sections=[_clean_sec("doc-1")],
        qdrant_points=[_clean_pt("doc-1"), aux_pt],
        qdrant_status="ok",
        minio_exists=True,
        has_duplicate_hash=False,
        expected_provider="ollama",
        expected_model="qwen3-embedding:4b",
        schema_has_004=True,
        schema_has_005=False,
    )
    assert act_ok == "KEEP_AS_IS"
    assert "MISSING_SECTION_ID" not in flags_ok
    assert est_ok["point_writes"] == 0

    # Primary EXTRACTED_TEXT point missing section_id MUST still trigger PAYLOAD_ONLY!
    bad_prim = _clean_pt("doc-2", section_id=None)
    act_bad, _r2, flags_bad, _s2, _e2 = upgrade_mod.classify_document(
        _clean_doc("doc-2"),
        sections=[_clean_sec("doc-2")],
        qdrant_points=[bad_prim],
        qdrant_status="ok",
        minio_exists=True,
        has_duplicate_hash=False,
        expected_provider="ollama",
        expected_model="qwen3-embedding:4b",
        schema_has_004=True,
        schema_has_005=False,
    )
    assert act_bad == "PAYLOAD_ONLY"
    assert "MISSING_SECTION_ID" in flags_bad

    # Optional --scan-relations flags REQUIRES_MIGRATION_005 when schema_has_005=False
    act_scan, _r3, flags_scan, _s3, est_scan = upgrade_mod.classify_document(
        _clean_doc("doc-3"),
        sections=[_clean_sec("doc-3", content="Căn cứ Quyết định số 100/QĐ-TEST ngày 01/01/2024.")],
        qdrant_points=[_clean_pt("doc-3"), aux_pt],
        qdrant_status="ok",
        minio_exists=True,
        has_duplicate_hash=False,
        expected_provider="ollama",
        expected_model="qwen3-embedding:4b",
        schema_has_004=True,
        schema_has_005=False,
        scan_relations=True,
    )
    assert act_scan == "RELATIONS_ONLY"
    assert "REQUIRES_MIGRATION_005" in flags_scan
    assert est_scan["point_writes"] == 0


def test_dual_detector_sets_both_sub_actions_in_single_primary_bucket():
    dual_text = (
        "Căn cứ Quyết định số 100/QĐ-TEST ngày 01/01/2024.\n"
        "Điều 1. Sửa đổi Điều 2 của Quyết định số 100/QĐ-TEST thành 450.000 đồng/tín chỉ.\n"
        "1. Khoản một.\n"
    )
    act, _r, _f, subs, est = upgrade_mod.classify_document(
        _clean_doc("dual-doc"),
        sections=[_clean_sec("dual-doc", heading="2", content=dual_text)],
        qdrant_points=[_clean_pt("dual-doc")],
        qdrant_status="ok",
        minio_exists=True,
        has_duplicate_hash=False,
        expected_provider="ollama",
        expected_model="qwen3-embedding:4b",
        schema_has_004=True,
        schema_has_005=True,
        scan_relations=True,
        scan_structure=True,
    )
    assert act == "RELATIONS_ONLY"
    assert subs == ["RELATIONS_ONLY", "STRUCTURE_ONLY"]
    assert est["point_writes"] == 0
    assert est["chunks_to_embed"] == 0


def _test_target(count):
    return {
        "postgres_db": "unit_db", "qdrant_collection": "unit_collection",
        "qdrant_status": "ok", "minio_status": "ok", "minio_verified_ok_count": count,
        "rabbitmq_status": {"status": "ok", "messages_ready": 0, "messages_unacknowledged": 0},
    }


def test_verify_against_baseline_667_table_catches_all_tampering_and_unverified(tmp_path: Path, monkeypatch):
    def _make_report(override_idx=None, override_fn=None, drop_idx=None, unverified=None):
        items = []
        protected = []
        for i in range(667):
            if drop_idx is not None and i == drop_idx:
                continue
            did = f"doc-{i:04d}"
            protected.append(did)
            it = {
                "document_id": did,
                "status": "INDEXED",
                "workflow_status": "PUBLISHED",
                "review_status": "APPROVED",
                "version_number": 1,
                "active_index_version": 1,
                "pending_index_version": None,
                "access_scope": "ALL",
                "minio_bucket": "knowdesk-documents",
                "minio_object_key": f"{did}/source.pdf",
                "minio_exists": True,
                "minio_etag": f"etag-{i}",
                "file_size_bytes": 1000,
                "content_hash": f"ch-{i}",
                "section_hashes": [[f"s-{i}", f"sh-{i}", "EXTRACTED_TEXT"]],
                "manual_locked_fields": [],
                "sections_manually_edited": False,
                "qdrant_point_count": 1,
                "qdrant_points_by_version": {"1": 1},
                "active_point_ids": [f"pt-{i}"],
                "staged_point_ids": [],
                "active_serving_versions": [1],
                "point_digests": {f"pt-{i}": f"pd-{i}"},
                **upgrade_mod._source_metadata_hashes({k: None for k in upgrade_mod.SOURCE_METADATA_FIELDS}),
            }
            if override_idx == i and override_fn:
                override_fn(it)
            items.append(it)
        return {
            "target": _test_target(len(items)),
            "totals": {"documents": len(items), "missing_document_id_points": 0, "orphan_qdrant_points": 0, "orphan_qdrant_doc_ids": 0,
                       "qdrant_points": sum(x["qdrant_point_count"] for x in items)},
            "protected_ids": protected,
            "items": items,
            "action_counts": {"KEEP_AS_IS": len(items)},
            "unverified_components": unverified or [],
        }

    baseline_path = tmp_path / "baseline_667.json"
    baseline_path.write_text(json.dumps(_make_report()), encoding="utf-8")

    # 1. No change, all components verified -> PASS
    monkeypatch.setattr(upgrade_mod, "collect_inventory", lambda _a: _make_report())
    r_ok = upgrade_mod.verify_against_baseline(SimpleNamespace(baseline_manifest=str(baseline_path)))
    assert r_ok["ok"] is True

    # 2. Missing 1 ID -> FAIL
    monkeypatch.setattr(upgrade_mod, "collect_inventory", lambda _a: _make_report(drop_idx=10))
    r_miss = upgrade_mod.verify_against_baseline(SimpleNamespace(baseline_manifest=str(baseline_path)))
    assert r_miss["ok"] is False

    # 3. Same 667 IDs but content_hash changed out-of-plan -> FAIL
    monkeypatch.setattr(upgrade_mod, "collect_inventory", lambda _a: _make_report(override_idx=5, override_fn=lambda x: x.update({"content_hash": "TAMPERED"})))
    r_hash = upgrade_mod.verify_against_baseline(SimpleNamespace(baseline_manifest=str(baseline_path)))
    assert r_hash["ok"] is False
    assert any("doc-0005" in iss for iss in r_hash["issues"])

    # 4. Same 667 IDs but access_scope changed out-of-plan -> FAIL
    monkeypatch.setattr(upgrade_mod, "collect_inventory", lambda _a: _make_report(override_idx=7, override_fn=lambda x: x.update({"access_scope": "ADMIN_ONLY"})))
    r_perm = upgrade_mod.verify_against_baseline(SimpleNamespace(baseline_manifest=str(baseline_path)))
    assert r_perm["ok"] is False
    assert any("doc-0007" in iss for iss in r_perm["issues"])

    # 5. Same 667 IDs but 1 doc lost vector OR swapped point ID (-1 + 1) -> FAIL
    monkeypatch.setattr(upgrade_mod, "collect_inventory", lambda _a: _make_report(override_idx=9, override_fn=lambda x: x.update({"qdrant_point_count": 0, "active_point_ids": [], "active_serving_versions": [], "point_digests": {}})))
    r_vec = upgrade_mod.verify_against_baseline(SimpleNamespace(baseline_manifest=str(baseline_path)))
    assert r_vec["ok"] is False
    assert any("doc-0009" in iss for iss in r_vec["issues"])

    monkeypatch.setattr(upgrade_mod, "collect_inventory", lambda _a: _make_report(override_idx=9, override_fn=lambda x: x.update({"active_point_ids": ["pt-SWAPPED"], "point_digests": {"pt-SWAPPED": "pd-9"}})))
    r_swap = upgrade_mod.verify_against_baseline(SimpleNamespace(baseline_manifest=str(baseline_path)))
    assert r_swap["ok"] is False
    assert any("doc-0009" in iss for iss in r_swap["issues"])

    # 6. Qdrant or MinIO unverified -> FAIL
    for comp in ("qdrant", "minio"):
        monkeypatch.setattr(upgrade_mod, "collect_inventory", lambda _a, c=comp: _make_report(unverified=[c]))
        r_unv = upgrade_mod.verify_against_baseline(SimpleNamespace(baseline_manifest=str(baseline_path)))
        assert r_unv["ok"] is False, f"{comp} unverified must fail verify!"


def test_verify_rejects_extra_orphan_point(tmp_path, monkeypatch):
    did = "demo"
    item = {
        "status": "INDEXED", "workflow_status": "PUBLISHED", "review_status": "APPROVED",
        "manual_locked_fields": [], "sections_manually_edited": False, "version_number": 1,
        "pending_index_version": None, "minio_bucket": "demo", "minio_object_key": "file",
        "minio_etag": "fake", "file_size_bytes": 17, "qdrant_points_by_version": {"1": 1},
        "staged_point_ids": [],
        "document_id": did, "qdrant_point_count": 1, "active_point_ids": ["pt1"],
        "active_index_version": 1, "active_serving_versions": [1],
        "content_hash": "h1", "section_hashes": [["s1", "h1", "EXTRACTED_TEXT"]],
        "minio_exists": True, "access_scope": "ALL", "point_digests": {"pt1": "p1"},
        **upgrade_mod._source_metadata_hashes({k: None for k in upgrade_mod.SOURCE_METADATA_FIELDS}),
    }
    baseline = {
        "protected_ids": [did], "items": [item], "unverified_components": [],
        "action_counts": {"KEEP_AS_IS": 1},
        "target": _test_target(1),
        "totals": {"documents": 1, "qdrant_points": 1, "missing_document_id_points": 0, "orphan_qdrant_points": 0,
                   "orphan_qdrant_doc_ids": 0},
    }
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps(baseline), encoding="utf-8")
    args = SimpleNamespace(baseline_manifest=str(path))
    current = json.loads(path.read_text(encoding="utf-8"))
    monkeypatch.setattr(upgrade_mod, "collect_inventory", lambda _: current)
    assert upgrade_mod.verify_against_baseline(args)["ok"]
    current["totals"].update(qdrant_points=2, orphan_qdrant_points=1, orphan_qdrant_doc_ids=1)
    assert not upgrade_mod.verify_against_baseline(args)["ok"]


@pytest.fixture
def fake_store(tmp_path, monkeypatch):
    """All connectors are fakes. Exercise the actual scroll, stats, plan and CLI."""

    ids = [f"synthetic-{i:03d}" for i in range(667)]
    store = SimpleNamespace(
        docs=[_clean_doc(did) for did in ids],
        sections=[_clean_sec(did, document_id=did, content_hash="cached") for did in ids],
        points=[SimpleNamespace(**_clean_pt(did, document_id=did)) for did in ids],
        queue={"status": "ok", "messages_ready": 0, "messages_unacknowledged": 0},
        offsets=[], write=Mock(), checkpoints=[],
    )
    store.sections[0]["heading"] = "2"

    def execute(sql, params=None):
        if "information_schema.tables" in sql:
            return SimpleNamespace(fetchone=lambda: {"exists": True})
        if "upgrade_checkpoints" in sql:
            rows = store.checkpoints
        elif "FROM documents.documents" in sql:
            rows = store.docs
        elif "FROM documents.document_sections" in sql:
            rows = store.sections
        else:
            rows = []
        if not sql.lstrip().startswith("SELECT"):
            store.write(sql)
        if params and "upgrade_checkpoints" not in sql:
            rows = [r for r in rows if params[0] in (r.get("id"), r.get("document_id"))]
        return SimpleNamespace(fetchall=lambda: rows, fetchone=lambda: rows[0] if rows else None)

    def scroll(*, collection_name, offset, limit, **kwargs):
        assert collection_name == "unit_collection" and kwargs["with_vectors"] is False
        store.offsets.append(offset)
        start = offset or 0
        end = start + limit
        return store.points[start:end], end if end < len(store.points) else None

    db = SimpleNamespace(execute=execute, close=lambda: None, commit=Mock(), rollback=Mock())
    store.open_rw = Mock(return_value=db)
    store.minio = SimpleNamespace(stat_object=Mock(return_value=SimpleNamespace(etag="offline", size=1000)))
    store.qdrant = SimpleNamespace(
        collection_exists=lambda _: True, scroll=scroll, upsert=store.write, set_payload=store.write,
        get_collection=lambda _: SimpleNamespace(config=SimpleNamespace(params=SimpleNamespace(vectors=None))),
    )
    monkeypatch.setattr(upgrade_mod, "_git_head_sha", lambda: "a" * 40)
    monkeypatch.setattr(upgrade_mod, "_connect_pg_readonly", lambda _: db)
    monkeypatch.setattr(upgrade_mod, "_detect_columns", lambda *a: set(store.docs[0]) | set(store.sections[0]))
    monkeypatch.setattr(upgrade_mod, "_connect_pg_rw", store.open_rw)
    monkeypatch.setattr(upgrade_mod, "_connect_qdrant", lambda *_: store.qdrant)
    monkeypatch.setattr(upgrade_mod, "_connect_minio", lambda *_: store.minio)
    monkeypatch.setattr(upgrade_mod, "_check_rabbitmq_queue", lambda _: dict(store.queue))
    store.options = [
        "--postgres-dsn", "postgresql://offline.invalid/unit_db", "--qdrant-host", "offline.invalid",
        "--qdrant-port", "16001", "--qdrant-collection", "unit_collection",
        "--minio-endpoint", "offline.invalid:19001", "--rabbitmq-mgmt-url", "http://offline.invalid:25673",
        "--rabbitmq-queue", "unit.queue", "--expected-doc-count", "667", "--scan-structure",
        "--report-dir", str(tmp_path),
    ]
    store.path = tmp_path / "plan.json"
    store.args = upgrade_mod.build_parser().parse_args([
        "apply", *store.options, "--apply", "--confirm-env", "unit_db", "--pilot",
        "--doc-ids", ids[0], "--plan-file", str(store.path), "--backup-manifest", str(tmp_path / "backup.json"),
    ])
    import hashlib
    files = []
    for kind in ("postgres_dump", "qdrant_snapshot", "minio_backup"):
        path = tmp_path / f"{kind}.snapshot"
        path.write_bytes(b"test backup")
        files.append({"kind": kind, "path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    Path(store.args.backup_manifest).write_text(json.dumps({"restore_verified": True, "files": files}))
    store.plan = upgrade_mod.collect_inventory(store.args)
    assert store.plan["apply_allowed"], store.plan["apply_block_reasons"]
    assert store.plan["items"][0]["primary_action"] == "STRUCTURE_ONLY"
    store.path.write_text(json.dumps(store.plan))
    store.args.baseline_manifest = str(store.path)
    return store


def test_inventory_pages_and_cli_exit(fake_store, capsys):
    f = fake_store
    assert f.offsets == [None, 250, 500]
    totals = f.plan["totals"]
    assert totals["documents"] == totals["qdrant_points"] == totals["sections"] == 667
    assert totals["orphan_qdrant_points"] == 0
    assert all(i["qdrant_point_count"] == 1 for i in f.plan["items"])
    assert upgrade_mod.main(["inventory", *f.options]) == 0
    assert upgrade_mod.main(["verify", *f.options, "--baseline-manifest", str(f.path)]) == 0
    capsys.readouterr()
    assert upgrade_mod.main(["verify", *f.options]) != 0
    assert "baseline" in capsys.readouterr().out
    f.queue["messages_ready"] = 1
    assert upgrade_mod.main(["plan", *f.options]) != 0
    assert "messages_ready" in capsys.readouterr().out
    f.write.assert_not_called()


@pytest.mark.parametrize("field", ["missing", "invalid", "items", "duplicate_item", "duplicate_id", "wrong_item",
                                   "access_scope", "empty", "partial", "checksum"])
def test_bad_baseline_fails_cli_even_with_667_matching_totals(fake_store, field):
    f = fake_store
    report = f.plan
    if field == "missing":
        f.args.baseline_manifest = str(f.path.with_name("absent.json"))
    elif field == "invalid":
        f.path.write_text("{invalid")
    else:
        if field == "items":
            report.pop("items")
        elif field == "duplicate_item":
            report["items"][0] = report["items"][1]
        elif field == "duplicate_id":
            report["protected_ids"][0] = report["protected_ids"][1]
        elif field == "wrong_item":
            report["items"][0]["document_id"] = "unexpected"
        elif field == "empty":
            report = {}
        elif field == "partial":
            report["items"].pop()
        elif field == "checksum":
            report["manifest_checksum"] = "bad"
        else:
            report["items"][0].pop(field)
        if field != "checksum":
            report.pop("manifest_checksum", None)
        f.path.write_text(json.dumps(report))
    assert upgrade_mod.main(["verify", *f.options, "--baseline-manifest", f.args.baseline_manifest]) != 0
    f.write.assert_not_called()


@pytest.mark.parametrize("change", ["lost", "outside", "missing", "blank", "whitespace", "swap", "payload",
                                    "minio", "sections", "version", "status", "point_version"])
def test_verify_from_paginated_store_detects_drift(fake_store, change):
    f = fake_store
    if change == "lost":
        f.points.pop()
    elif change in {"outside", "missing", "blank", "whitespace"}:
        payload = {} if change == "missing" else {"document_id": {"outside": "other", "blank": "", "whitespace": "  "}[change]}
        f.points.append(SimpleNamespace(id="extra", payload=payload))
        totals = upgrade_mod.collect_inventory(f.args)["totals"]
        assert totals["qdrant_points"] == 668 and totals["orphan_qdrant_points"] == 1
        assert totals["orphan_qdrant_doc_ids"] == int(change == "outside")
        assert totals["missing_document_id_points"] == int(change != "outside")
    elif change == "swap":
        a, b = f.points[0], f.points[-1]
        a.payload["document_id"], b.payload["document_id"] = b.payload["document_id"], a.payload["document_id"]
    elif change == "payload":
        f.points[5].payload["access_scope"] = "ADMIN_ONLY"
    elif change == "minio":
        f.minio.stat_object.return_value.etag = "other"
    elif change == "sections":
        f.sections[0]["content"] = "changed"
    elif change == "version":
        f.docs[0]["version_number"] = 2
    elif change == "status":
        f.docs[0]["workflow_status"] = "REVOKED"
    else:
        f.points[0].payload["index_version"] = 2
    result = upgrade_mod.verify_against_baseline(f.args)
    assert not result["ok"] and result["issues"]
    assert upgrade_mod.main(["verify", *f.options, "--baseline-manifest", str(f.path)]) != 0
    f.write.assert_not_called()


@pytest.mark.parametrize(("change", "reason"), [
    ("minio", "MinIO"), ("qdrant", "Qdrant"), ("rabbitmq", "RabbitMQ"),
    ("messages_ready", "messages_ready"), ("messages_unacknowledged", "messages_unacknowledged"),
    ("unknown", "messages_ready"), ("PENDING", "job"), ("PROCESSING", "job"), ("UNKNOWN", "job"),
    ("missing_file", "MinIO"), ("missing_point", "qdrant_point_count"),
    ("access", "access_scope"), ("hash", "section_hashes"),
])
def test_recheck_after_plan_blocks_before_any_write(fake_store, change, reason):
    f = fake_store
    if change == "minio":
        f.minio = None
    elif change == "qdrant":
        f.qdrant.scroll = Mock(side_effect=TimeoutError())
    elif change == "rabbitmq":
        f.queue["status"] = "unknown"
    elif change == "unknown":
        f.queue.pop("messages_ready")
    elif change.startswith("messages_"):
        f.queue[change] = 1
    elif change == "missing_file":
        f.minio.stat_object.side_effect = RuntimeError("NoSuchKey")
    elif change == "missing_point":
        f.points.pop()
    elif change == "access":
        f.docs[-1]["access_scope"] = "ADMIN_ONLY"
    elif change == "hash":
        f.sections[-1]["content"] = "changed"
    else:
        f.docs[-1]["status"] = change
    if change not in {"missing_point", "access", "hash"}:
        report = upgrade_mod.collect_inventory(f.args)
        assert not report["apply_allowed"]
        assert reason in str(report["apply_block_reasons"])
    with pytest.raises(SystemExit, match=reason):
        upgrade_mod.apply_plan(f.args)
    f.open_rw.assert_not_called()
    f.write.assert_not_called()


@pytest.mark.parametrize("change", ["head", "git_commit", "manifest_checksum", "plan_checksum", "bad_manifest",
                                    "bad_plan", "db", "collection", "budget", "six", "outside", "no_backup"])
def test_apply_fail_closed(fake_store, monkeypatch, change):
    f = fake_store
    if change == "head":
        monkeypatch.setattr(upgrade_mod, "_git_head_sha", lambda: "unknown")
    elif change in {"git_commit", "manifest_checksum", "plan_checksum"}:
        f.plan.pop(change)
    elif change == "bad_manifest":
        f.plan["manifest_checksum"] = "tampered"
        f.plan["plan_checksum"] = upgrade_mod._plan_checksum(f.plan)
    elif change == "bad_plan":
        f.plan["items"][0]["sub_actions"] = ["PAYLOAD_ONLY"]
    elif change == "db":
        f.args.postgres_dsn = "postgresql://offline.invalid/unit_db?dbname=other"
    elif change == "collection":
        f.args.qdrant_collection = "other"
    elif change == "budget":
        f.args.max_point_writes = 1
    elif change == "six":
        f.args.doc_ids = ",".join(f.plan["protected_ids"][:6])
    elif change == "outside":
        f.args.doc_ids = "outside"
    else:
        f.args.backup_manifest = ""
    f.path.write_text(json.dumps(f.plan))
    with pytest.raises(SystemExit):
        upgrade_mod.apply_plan(f.args)
    f.open_rw.assert_not_called()
    f.write.assert_not_called()


def test_mock_pilot_writes_only_structure_then_resumes_with_spent_budget(fake_store):
    f = fake_store
    f.args.run_id = "synthetic-run"
    f.args.max_docs = 1
    result = upgrade_mod.apply_plan(f.args)
    assert result["succeeded"] == 1 and result["failed"] == 0, result
    assert result["spent"] == {"docs": 1, "model_calls": 0, "point_writes": 0, "ocr_pages": 0, "embed_chunks": 0}
    assert any("INSERT INTO documents.document_structure_nodes" in call.args[0] for call in f.write.call_args_list)
    f.write.reset_mock()
    f.checkpoints = [{"document_id": f.args.doc_ids, "status": "FAILED", "attempts": 1,
                      "plan_checksum": f.plan["plan_checksum"], "evidence": {"spent": result["spent"]}}]
    f.args.resume = True
    resumed = upgrade_mod.apply_plan(f.args)
    assert resumed["skipped"] == 1 and resumed["spent"] == result["spent"]
    f.write.assert_not_called()


def test_explicit_approved_field_exception_is_limited_to_one_id(fake_store, tmp_path):
    f = fake_store
    allowed = tmp_path / "allowed.json"
    allowed.write_text(json.dumps({f.docs[1]["id"]: ["review_status"]}))
    f.args.allowed_changes_file = str(allowed)
    f.docs[1]["review_status"] = "NEEDS_REVIEW"
    assert upgrade_mod.verify_against_baseline(f.args)["ok"]
    f.docs[0]["review_status"] = "NEEDS_REVIEW"
    assert not upgrade_mod.verify_against_baseline(f.args)["ok"]


def test_bad_checksum_and_missing_items_do_not_hide_both_swapped_ids(fake_store):
    f = fake_store
    f.plan.pop("items")
    f.plan["protected_ids"][1] = "vanished-id"
    f.path.write_text(json.dumps(f.plan))
    result = upgrade_mod.verify_against_baseline(f.args)
    assert not result["ok"]
    for message in ("items", "manifest_checksum", "vanished-id", f.docs[1]["id"]):
        assert message in str(result["issues"])


def test_paginated_document_points_and_repeated_offset_fail_closed(fake_store):
    f = fake_store
    pages = iter([([1, 2], 0), ([3], None)])
    f.qdrant.scroll = Mock(side_effect=lambda **_: next(pages))
    assert upgrade_mod._scroll_all_doc_points(f.qdrant, "unit_collection", "synthetic-000", page_size=2) == [1, 2, 3]
    f.qdrant.scroll = Mock(return_value=([], 1))
    with pytest.raises(ValueError, match="offset"):
        upgrade_mod._scroll_all_doc_points(f.qdrant, "unit_collection", "synthetic-000")
    with pytest.raises(SystemExit, match="Qdrant"):
        upgrade_mod.apply_plan(f.args)
    f.write.assert_not_called()


def test_rollback_uses_mock_checkpoint_and_requires_idle_store(fake_store):
    f = fake_store
    f.args.run_id = "fake-rollback"
    f.queue["messages_ready"] = 2
    with pytest.raises(SystemExit, match="RabbitMQ"):
        upgrade_mod.rollback_run(f.args)
    f.open_rw.assert_not_called()
    f.write.assert_not_called()
    f.queue["messages_ready"] = 0
    f.checkpoints = [{"document_id": f.args.doc_ids, "action": "STRUCTURE_ONLY",
                      "previous_state": {"created_structure_node_ids": ["fake-node"]}}]
    assert upgrade_mod.rollback_run(f.args)["reverted"] == 1
    assert any("DELETE FROM documents.document_structure_nodes" in c.args[0] for c in f.write.call_args_list)
