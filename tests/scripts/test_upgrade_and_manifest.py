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


def test_classify_500_synthetic_docs_all_buckets_mutually_exclusive():
    # Build 500 synthetic docs covering all 9 action buckets!
    docs = []
    # 100 KEEP_AS_IS
    for i in range(100):
        docs.append(("KEEP_AS_IS", {
            "id": f"keep-{i}", "status": "INDEXED", "workflow_status": "PUBLISHED",
            "review_status": "APPROVED", "access_scope": "ALL", "version_number": 1,
            "active_index_version": 1, "content_hash": f"h-keep-{i}", "embedding_provider": "fastembed",
            "embedding_model": "minilm", "embedding_dim": 384, "validity_mode": "CONFIRMED_NO_EXPIRY",
            "effective_from": None, "effective_to": None, "section_count": 2, "ocr_used": False,
            "original_filename": f"keep_{i}.pdf", "mime_type": "application/pdf",
            "minio_bucket": "b", "minio_object_key": f"keep-{i}.pdf",
        }, [{"id": f"sk-{i}", "source_kind": "EXTRACTED_TEXT", "location": "Trang 1", "content": "Nội dung chuẩn.", "sheet_name": None, "row_start": None}], [
            {"id": f"pk-{i}", "payload": {"source_kind": "EXTRACTED_TEXT", "section_id": f"sk-{i}", "workflow_status": "PUBLISHED", "validity_mode": "CONFIRMED_NO_EXPIRY", "access_scope": "ALL", "embedding_provider": "fastembed", "embedding_model": "minilm"}}
        ], True))

    # 150 PAYLOAD_ONLY (valid vectors/sections, missing source_kind/workflow_status)
    for i in range(150):
        docs.append(("PAYLOAD_ONLY", {
            "id": f"pay-{i}", "status": "INDEXED", "workflow_status": "PUBLISHED",
            "review_status": "LEGACY_UNVERIFIED", "access_scope": "ALL", "version_number": 1,
            "active_index_version": 1, "content_hash": f"h-pay-{i}", "embedding_provider": "fastembed",
            "embedding_model": "minilm", "embedding_dim": 384, "validity_mode": "UNKNOWN",
            "effective_from": None, "effective_to": None, "section_count": 1, "ocr_used": False,
            "original_filename": f"pay_{i}.pdf", "mime_type": "application/pdf",
            "minio_bucket": "b", "minio_object_key": f"pay-{i}.pdf",
        }, [{"id": f"sp-{i}", "source_kind": "EXTRACTED_TEXT", "location": "Trang 1", "content": "Quy định hợp lệ.", "sheet_name": None, "row_start": None}], [
            {"id": f"pp-{i}", "payload": {"access_scope": "ALL", "content": "Quy định hợp lệ."}}
        ], True))

    # 40 METADATA_REVIEW_ONLY (missing dates / suspect metadata)
    for i in range(40):
        docs.append(("METADATA_REVIEW_ONLY", {
            "id": f"meta-{i}", "status": "INDEXED", "workflow_status": "PUBLISHED",
            "review_status": "LEGACY_UNVERIFIED", "access_scope": "ALL", "version_number": 1,
            "active_index_version": 1, "content_hash": f"h-meta-{i}", "embedding_provider": "fastembed",
            "embedding_model": "minilm", "embedding_dim": 384, "validity_mode": "UNKNOWN",
            "effective_from": "2020-01-01", "effective_to": "2027-01-01", "section_count": 1, "ocr_used": False,
            "original_filename": f"meta_{i}.pdf", "mime_type": "application/pdf",
            "minio_bucket": "b", "minio_object_key": f"meta-{i}.pdf",
        }, [{"id": f"sm-{i}", "source_kind": "EXTRACTED_TEXT", "location": "Trang 1", "content": "OK.", "sheet_name": None, "row_start": None}], [
            {"id": f"pm-{i}", "payload": {"source_kind": "EXTRACTED_TEXT", "section_id": f"sm-{i}", "workflow_status": "PUBLISHED", "validity_mode": "UNKNOWN", "access_scope": "ALL", "embedding_provider": "fastembed", "embedding_model": "minilm"}}
        ], True))

    # 70 REEMBED_FROM_SECTIONS (sections exist, Qdrant vectors missing!)
    for i in range(70):
        docs.append(("REEMBED_FROM_SECTIONS", {
            "id": f"reemb-{i}", "status": "INDEXED", "workflow_status": "PUBLISHED",
            "review_status": "APPROVED", "access_scope": "ALL", "version_number": 1,
            "active_index_version": 1, "content_hash": f"h-reemb-{i}", "embedding_provider": "fastembed",
            "embedding_model": "minilm", "embedding_dim": 384, "validity_mode": "UNKNOWN",
            "effective_from": None, "effective_to": None, "section_count": 2, "ocr_used": False,
            "original_filename": f"reemb_{i}.pdf", "mime_type": "application/pdf",
            "minio_bucket": "b", "minio_object_key": f"reemb-{i}.pdf",
        }, [{"id": f"sr-{i}", "source_kind": "EXTRACTED_TEXT", "location": "Trang 1", "content": "Đoạn sạch.", "sheet_name": None, "row_start": None}], [], True))

    # 50 REEXTRACT_TEXT_ONLY (XLSX missing row numbers)
    for i in range(50):
        docs.append(("REEXTRACT_TEXT_ONLY", {
            "id": f"xls-{i}", "status": "INDEXED", "workflow_status": "PUBLISHED",
            "review_status": "LEGACY_UNVERIFIED", "access_scope": "ALL", "version_number": 1,
            "active_index_version": 1, "content_hash": f"h-xls-{i}", "embedding_provider": "fastembed",
            "embedding_model": "minilm", "embedding_dim": 384, "validity_mode": "UNKNOWN",
            "effective_from": None, "effective_to": None, "section_count": 1, "ocr_used": False,
            "original_filename": f"bang_{i}.xlsx", "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "minio_bucket": "b", "minio_object_key": f"xls-{i}.xlsx",
        }, [{"id": f"sx-{i}", "source_kind": "EXTRACTED_TEXT", "location": "Sheet1", "content": "BH-001 | 100", "sheet_name": "Sheet1", "row_start": None}], [], True))

    # 40 OCR_REQUIRED (garbled text / empty sections with needs_ocr=True)
    for i in range(40):
        docs.append(("OCR_REQUIRED", {
            "id": f"ocr-{i}", "status": "FAILED", "workflow_status": "PUBLISHED",
            "review_status": "NEEDS_REVIEW", "access_scope": "ALL", "version_number": 1,
            "active_index_version": 1, "content_hash": None, "embedding_provider": None,
            "embedding_model": None, "embedding_dim": None, "validity_mode": "UNKNOWN",
            "effective_from": None, "effective_to": None, "section_count": 0, "needs_ocr": True, "ocr_used": False,
            "original_filename": f"scan_{i}.pdf", "mime_type": "application/pdf",
            "minio_bucket": "b", "minio_object_key": f"ocr-{i}.pdf",
        }, [], [], True))

    # 15 MISSING_SOURCE_MANUAL
    for i in range(15):
        docs.append(("MISSING_SOURCE_MANUAL", {
            "id": f"miss-{i}", "status": "INDEXED", "workflow_status": "PUBLISHED",
            "review_status": "APPROVED", "access_scope": "ALL", "version_number": 1,
            "active_index_version": 1, "content_hash": f"h-miss-{i}", "embedding_provider": "fastembed",
            "embedding_model": "minilm", "embedding_dim": 384, "validity_mode": "UNKNOWN",
            "effective_from": None, "effective_to": None, "section_count": 0, "ocr_used": False,
            "original_filename": f"miss_{i}.pdf", "mime_type": "application/pdf",
            "minio_bucket": "b", "minio_object_key": f"miss-{i}.pdf",
        }, [], [], False))

    # 15 SKIP_ACTIVE_JOB
    for i in range(15):
        docs.append(("SKIP_ACTIVE_JOB", {
            "id": f"job-{i}", "status": "PROCESSING", "workflow_status": "DRAFT",
            "review_status": "NEEDS_REVIEW", "access_scope": "ALL", "version_number": 1,
            "active_index_version": 1, "content_hash": None, "embedding_provider": None,
            "embedding_model": None, "embedding_dim": None, "validity_mode": "UNKNOWN",
            "effective_from": None, "effective_to": None, "section_count": 0, "ocr_used": False,
            "original_filename": f"job_{i}.pdf", "mime_type": "application/pdf",
            "minio_bucket": "b", "minio_object_key": f"job-{i}.pdf",
        }, [], [], True))

    # 20 CONFLICT_OR_DUPLICATE (inverted validity dates)
    for i in range(20):
        docs.append(("CONFLICT_OR_DUPLICATE", {
            "id": f"conf-{i}", "status": "INDEXED", "workflow_status": "PUBLISHED",
            "review_status": "CONFLICT", "access_scope": "ALL", "version_number": 1,
            "active_index_version": 1, "content_hash": f"h-conf-{i}", "embedding_provider": "fastembed",
            "embedding_model": "minilm", "embedding_dim": 384, "validity_mode": "CONFLICT",
            "effective_from": "2027-06-01", "effective_to": "2027-05-01", "section_count": 1, "ocr_used": False,
            "original_filename": f"conf_{i}.pdf", "mime_type": "application/pdf",
            "minio_bucket": "b", "minio_object_key": f"conf-{i}.pdf",
        }, [{"id": f"sc-{i}", "source_kind": "EXTRACTED_TEXT", "location": "Trang 1", "content": "Xung đột ngày.", "sheet_name": None, "row_start": None}], [], True))

    assert len(docs) == 500
    counts = {}
    for expected_bucket, doc, secs, pts, minio_ok in docs:
        action, _reasons, _flags, _est = upgrade_mod.classify_document(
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
    assert counts["KEEP_AS_IS"] == 100
    assert counts["PAYLOAD_ONLY"] == 150
    assert counts["REEMBED_FROM_SECTIONS"] == 70
    assert counts["OCR_REQUIRED"] == 40
    assert counts["MISSING_SOURCE_MANUAL"] == 15
    assert counts["SKIP_ACTIVE_JOB"] == 15
    assert counts["CONFLICT_OR_DUPLICATE"] == 20


def test_apply_plan_refuses_without_safety_flags():
    ns = SimpleNamespace(
        apply=False,
        plan_file="",
        backup_verified=False,
        confirm_env="",
        postgres_dsn="postgresql://u:p@localhost:5432/knowdesk_ai",
    )
    with pytest.raises(SystemExit):
        upgrade_mod.apply_plan(ns)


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
    assert summary["staged_ready"] == 2  # a.txt and v2.txt
    assert summary["duplicate_count"] == 1  # a_dup.txt
    assert summary["potential_versions_count"] == 1  # v2.txt shares title with a.txt
    assert summary["skipped_count"] == 3
    assert all(it["workflow_status"] == "PENDING_REVIEW" for it in summary["staged"])
    assert (stage_dir / "staging_manifest.json").exists()
    assert summary["staged"][0]["file_url"] == "https://vinhuni.edu.vn/a.txt"
