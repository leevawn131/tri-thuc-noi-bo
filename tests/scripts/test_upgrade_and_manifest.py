import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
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


def test_apply_plan_refuses_missing_backup_empty_allowlist_and_tampered_checksum(tmp_path: Path):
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
    plan_file.write_text(json.dumps({
        "manifest_checksum": "m1", "git_commit": head_sha, "config_version": "v2",
        "plan_checksum": "BAD_CHECKSUM", "apply_allowed": True,
        "target": {"postgres_db": "knowdesk_ai_test", "qdrant_collection": "col_test"},
        "items": [{"document_id": "d1", "primary_action": "PAYLOAD_ONLY", "sub_actions": []}],
    }), encoding="utf-8")
    ns_bad = SimpleNamespace(
        apply=True, plan_file=str(plan_file), backup_manifest=str(valid_manifest),
        confirm_env="knowdesk_ai_test", doc_ids="d1", allow_ids_file=None,
        qdrant_collection="col_test",
        postgres_dsn="postgresql://u:p@localhost:15432/knowdesk_ai_test",
    )
    with pytest.raises(SystemExit, match="plan_checksum"):
        upgrade_mod.apply_plan(ns_bad)

    # 3. Stale git_commit plan MUST be refused!
    stale_cs = upgrade_mod._canonical_sha256({
        "manifest_checksum": "m1", "git_commit": "00000000deadbeef", "config_version": "v2",
        "actions": [("d1", "PAYLOAD_ONLY", [])],
    })
    plan_file.write_text(json.dumps({
        "manifest_checksum": "m1", "git_commit": "00000000deadbeef", "config_version": "v2",
        "plan_checksum": stale_cs, "apply_allowed": True,
        "target": {"postgres_db": "knowdesk_ai_test", "qdrant_collection": "col_test"},
        "items": [{"document_id": "d1", "primary_action": "PAYLOAD_ONLY", "sub_actions": []}],
    }), encoding="utf-8")
    with pytest.raises(SystemExit, match="commit"):
        upgrade_mod.apply_plan(ns_bad)

    # 4. Collection mismatch MUST be refused!
    good_cs = upgrade_mod._canonical_sha256({
        "manifest_checksum": "m1", "git_commit": head_sha, "config_version": "v2",
        "actions": [("d1", "PAYLOAD_ONLY", [])],
    })
    plan_file.write_text(json.dumps({
        "manifest_checksum": "m1", "git_commit": head_sha, "config_version": "v2",
        "plan_checksum": good_cs, "apply_allowed": True,
        "target": {"postgres_db": "knowdesk_ai_test", "qdrant_collection": "other_col"},
        "items": [{"document_id": "d1", "primary_action": "PAYLOAD_ONLY", "sub_actions": []}],
    }), encoding="utf-8")
    with pytest.raises(SystemExit, match="collection"):
        upgrade_mod.apply_plan(ns_bad)

    # 5. Empty allowlist MUST be rejected even with valid plan checksum & matching HEAD
    plan_file.write_text(json.dumps({
        "manifest_checksum": "m1", "git_commit": head_sha, "config_version": "v2",
        "plan_checksum": good_cs, "apply_allowed": True,
        "target": {"postgres_db": "knowdesk_ai_test", "qdrant_collection": "col_test"},
        "items": [{"document_id": "d1", "primary_action": "PAYLOAD_ONLY", "sub_actions": []}],
    }), encoding="utf-8")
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
            }
            if override_idx == i and override_fn:
                override_fn(it)
            items.append(it)
        return {
            "totals": {"documents": len(items), "qdrant_points": sum(x["qdrant_point_count"] for x in items)},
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
