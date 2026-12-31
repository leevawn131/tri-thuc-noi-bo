#!/usr/bin/env python3
"""Safe incremental inventory, planning, apply, verification, and rollback tool for KnowDesk AI.

Subcommands:
  inventory  (default --dry-run, strictly read-only on PG/Qdrant/MinIO/RabbitMQ)
  plan       (default --dry-run, mutually-exclusive per-ID upgrade plan JSON/CSV/Markdown)
  apply      (requires --apply, --plan-file, --confirm-env, --backup-manifest, explicit allowlist & budgets)
  verify     (read-only reconciliation against baseline protected_ids set + Qdrant versions/scopes)
  rollback   (reverts checkpointed state per run/ID; NEVER restores revoked docs or widened access!)

Reports are stored outside Git in data/upgrade-reports/ with private document text redacted.
"""

from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
import uuid

REPO_ROOT = Path(__file__).resolve().parents[1]
PROC_SVC_DIR = REPO_ROOT / "backend" / "processing-service"
DOC_SVC_RELATION_FILE = REPO_ROOT / "backend" / "document-service" / "app" / "services" / "relation_service.py"
if str(PROC_SVC_DIR) not in sys.path:
    sys.path.insert(0, str(PROC_SVC_DIR))


def _load_resolve_relation_target():
    """Load resolve_relation_target via importlib to avoid app.* namespace clash."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("doc_svc_relation_service_for_upgrade", DOC_SVC_RELATION_FILE)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Không thể nạp relation_service từ {DOC_SVC_RELATION_FILE}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.resolve_relation_target


def _scroll_all_doc_points(
    qclient,
    collection_name: str,
    doc_id: str,
    *,
    with_vectors: bool = False,
    page_size: int = 250,
) -> list[Any]:
    """Paginate ALL Qdrant points for a document_id (never silently truncate at 1000!)."""
    from qdrant_client import models as qmodels

    collected: list[Any] = []
    offset = None
    offsets = set()
    doc_filter = qmodels.Filter(
        must=[qmodels.FieldCondition(key="document_id", match=qmodels.MatchValue(value=doc_id))]
    )
    while True:
        if offset in offsets:
            raise ValueError("Qdrant scroll lặp offset.")
        offsets.add(offset)
        recs, offset = qclient.scroll(
            collection_name=collection_name,
            scroll_filter=doc_filter,
            limit=page_size,
            offset=offset,
            with_payload=True,
            with_vectors=with_vectors,
        )
        collected.extend(recs)
        if offset is None:
            break
    return collected

PRIMARY_ACTIONS: tuple[str, ...] = (
    "KEEP_AS_IS",
    "RELATIONS_ONLY",
    "STRUCTURE_ONLY",
    "METADATA_REVIEW_ONLY",
    "PAYLOAD_ONLY",
    "REEMBED_FROM_SECTIONS",
    "REEXTRACT_TEXT_ONLY",
    "OCR_REQUIRED",
    "MISSING_SOURCE_MANUAL",
    "SKIP_ACTIVE_JOB",
    "CONFLICT_OR_DUPLICATE",
    "NEEDS_REVIEW",
)
MUTATING_ACTIONS = frozenset(
    {
        "RELATIONS_ONLY",
        "STRUCTURE_ONLY",
        "METADATA_REVIEW_ONLY",
        "PAYLOAD_ONLY",
        "REEMBED_FROM_SECTIONS",
        "REEXTRACT_TEXT_ONLY",
        "OCR_REQUIRED",
    }
)
DEFAULT_REPORT_DIR = Path("data/upgrade-reports")
PILOT_MAX_DOCS = 5
SUBSEQUENT_BATCH_MAX_DOCS = 20
CONFIG_VERSION = "knowdesk-upgrade-v3"
SOURCE_METADATA_FIELDS = ("document_code", "issued_date", "effective_from", "effective_to")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_sha256(obj: Any) -> str:
    encoded = json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _normalize_source_metadata_value(key: str, val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    if key in {"issued_date", "effective_from", "effective_to"} and isinstance(val, str):
        s = val.strip()
        if len(s) >= 10:
            try:
                return date.fromisoformat(s[:10]).isoformat()
            except ValueError:
                return s
        return s
    return val


def _source_metadata_hashes(doc: dict[str, Any]) -> dict[str, str]:
    # Keep values out of the manifest. Even a NULL value has a digest so that
    # a missing proof or omitted SQL column can never be mistaken for NULL.
    return {
        f"{key}_hash": _canonical_sha256(_normalize_source_metadata_value(key, doc[key]))
        for key in SOURCE_METADATA_FIELDS
        if key in doc
    }


def _metadata_matches(item: dict[str, Any], doc: dict[str, Any]) -> bool:
    if not all(key in doc for key in SOURCE_METADATA_FIELDS):
        return False
    expected_hashes = _source_metadata_hashes(doc)
    return len(expected_hashes) == len(SOURCE_METADATA_FIELDS) and all(
        isinstance(item.get(hkey), str) and bool(item.get(hkey)) and item.get(hkey) == digest
        for hkey, digest in expected_hashes.items()
    )


def _short_hash(val: str) -> str:
    return hashlib.sha256((val or "").encode("utf-8")).hexdigest()[:16]


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _is_garbled(text: str) -> bool:
    if not text:
        return True
    if len(re.findall(r"\(cid:\d+\)", text)) >= 2:
        return True
    if text.count("\ufffd") >= 2:
        return True
    return False


def _git_head_sha() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=str(REPO_ROOT),
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out or "unknown"
    except Exception:
        return "unknown"


def _detect_columns(conn, schema: str, table: str) -> set[str]:
    rows = conn.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = %s
        """,
        (schema, table),
    ).fetchall()
    return {r["column_name"] for r in rows}


def _check_rabbitmq_queue(args: argparse.Namespace) -> dict[str, Any]:
    if not args.rabbitmq_mgmt_url:
        return {"status": "unknown", "reason": "Chưa cung cấp --rabbitmq-mgmt-url"}
    import httpx

    url = f"{args.rabbitmq_mgmt_url.rstrip('/')}/api/queues/%2F/{args.rabbitmq_queue}"
    try:
        resp = httpx.get(url, auth=(args.rabbitmq_user, args.rabbitmq_pass), timeout=5.0)
        if resp.status_code == 200:
            body = resp.json()
            return {
                "status": "ok",
                "messages_ready": body.get("messages_ready"),
                "messages_unacknowledged": body.get("messages_unacknowledged"),
            }
        return {"status": "unknown", "reason": f"HTTP {resp.status_code}"}
    except Exception as exc:
        return {"status": "unknown", "reason": type(exc).__name__}


def _target_db(dsn: str) -> str:
    # Parse exactly as the PostgreSQL client does (including query overrides).
    from psycopg.conninfo import conninfo_to_dict
    try:
        return conninfo_to_dict(dsn).get("dbname", "")
    except Exception:
        raise SystemExit("Không xác định được DB đích từ DSN.") from None


def _connect_pg_readonly(dsn: str):
    import psycopg
    from psycopg.rows import dict_row

    conn = psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10, autocommit=True)
    conn.execute("SET default_transaction_read_only = on;")
    return conn


def _connect_pg_rw(dsn: str):
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10)


def _connect_qdrant(host: str, port: int):
    from qdrant_client import QdrantClient

    return QdrantClient(host=host, port=port, timeout=30.0)


def _connect_minio(endpoint: str | None, access_key: str | None, secret_key: str | None, secure: bool):
    if not endpoint:
        return None
    from minio import Minio

    return Minio(endpoint, access_key=access_key or "", secret_key=secret_key or "", secure=secure)


def _has_relation_candidates(sections: list[dict[str, Any]]) -> bool:
    pattern = re.compile(
        r"\b(?:căn\s+cứ|dựa\s+vào|sửa\s+đổi|bổ\s+sung|bãi\s+bỏ|thay\s+thế|đính\s+chính|gia\s+hạn|tạm\s+ngưng)\b[^.\n]{0,120}\d+\s*/\s*[A-ZĐÂĂÊÔƠƯ]",
        flags=re.IGNORECASE,
    )
    return any(pattern.search(f"{s.get('heading', '')}\n{s.get('content', '')}") for s in sections)


def _has_broken_headings_or_clauses(sections: list[dict[str, Any]]) -> bool:
    for s in sections:
        h = str(s.get("heading") or "").strip()
        if re.fullmatch(r"\d{1,3}", h):
            return True
        if re.search(r"^\s*Điều\s+\d+", str(s.get("content") or ""), flags=re.MULTILINE):
            return True
    return False


def classify_document(
    doc: dict[str, Any],
    *,
    sections: list[dict[str, Any]],
    qdrant_points: list[dict[str, Any]],
    qdrant_status: str = "ok",
    minio_exists: bool | None,
    has_duplicate_hash: bool,
    expected_provider: str | None,
    expected_model: str | None,
    expected_dim: int | None = None,
    schema_has_004: bool,
    schema_has_005: bool = False,
    has_structure_nodes: bool = False,
    has_relations: bool = False,
    scan_relations: bool = False,
    scan_structure: bool = False,
) -> tuple[str, list[str], list[str], list[str], dict[str, Any]]:
    """Assign EXACTLY ONE mutually-exclusive primary action plus ordered sub_actions, flags & estimates."""
    reasons: list[str] = []
    flags: list[str] = []
    sub_actions: list[str] = []
    estimates = {
        "pages_to_ocr": 0,
        "chunks_to_embed": 0,
        "chunks_reusable": 0,
        "point_writes": 0,
        "needs_file_download": False,
        "estimated_bytes_download": 0,
        "model_calls": 0,
    }

    status = str(doc.get("status") or "")
    wf = str(doc.get("workflow_status") or "PUBLISHED")
    if status in {"PENDING", "PROCESSING"}:
        return "SKIP_ACTIVE_JOB", ["Tài liệu đang ở trạng thái PENDING/PROCESSING"], ["ACTIVE_JOB"], [], estimates

    if wf == "REVOKED":
        flags.append("REVOKED")

    if has_duplicate_hash:
        return "CONFLICT_OR_DUPLICATE", ["Phát hiện trùng lặp content_hash với tài liệu khác (không tự gộp/xóa)"], ["DUPLICATE_HASH"], [], estimates

    if doc.get("scope_review_required"):
        flags.append("SCOPE_REVIEW_REQUIRED")
    eff_from = doc.get("effective_from")
    eff_to = doc.get("effective_to")
    if eff_from and eff_to and str(eff_from) > str(eff_to):
        return "CONFLICT_OR_DUPLICATE", ["Khoảng ngày hiệu lực bị đảo ngược"], ["DATE_CONFLICT"], [], estimates

    # Unknown infrastructure state MUST NEVER be misclassified as missing vectors/files!
    if qdrant_status != "ok":
        flags.append("QDRANT_UNVERIFIED")
        return "NEEDS_REVIEW", [f"Chưa xác minh được trạng thái Qdrant ({qdrant_status})"], flags, [], estimates

    if minio_exists is False:
        flags.append("MISSING_SOURCE_FILE")
        if not sections:
            return "MISSING_SOURCE_MANUAL", ["Mất tệp gốc MinIO và chưa có sections đã trích"], flags, [], estimates
        reasons.append("Mất tệp gốc trong MinIO nhưng vẫn còn sections đã trích")
        if not qdrant_points:
            estimates["chunks_to_embed"] = len(sections)
            estimates["point_writes"] = len(sections)
            return "REEMBED_FROM_SECTIONS", [*reasons, "Thiếu vector Qdrant; tạo từ sections sẵn có"], flags, ["REEMBED_FROM_SECTIONS"], estimates
        return "MISSING_SOURCE_MANUAL", reasons, flags, [], estimates

    if not sections:
        if minio_exists is True or minio_exists is None:
            estimates["needs_file_download"] = True
            estimates["estimated_bytes_download"] = int(doc.get("file_size_bytes") or 0)
            if doc.get("needs_ocr") or str(doc.get("original_filename") or "").lower().endswith((".png", ".jpg", ".jpeg")):
                estimates["pages_to_ocr"] = 1
                return "OCR_REQUIRED", ["Chưa có sections và tài liệu là ảnh/cần OCR"], flags, ["OCR_REQUIRED"], estimates
            return "REEXTRACT_TEXT_ONLY", ["Chưa có sections đã trích; cần đọc lại tệp gốc"], flags, ["REEXTRACT_TEXT_ONLY"], estimates
        return "MISSING_SOURCE_MANUAL", ["Chưa có sections và không xác định được tệp gốc"], flags, [], estimates

    garbled_pages = sorted(
        {
            int(s.get("page_number") or 1)
            for s in sections
            if _is_garbled(str(s.get("content") or ""))
        }
    )
    if garbled_pages:
        estimates["needs_file_download"] = True
        estimates["estimated_bytes_download"] = int(doc.get("file_size_bytes") or 0)
        estimates["pages_to_ocr"] = len(garbled_pages)
        flags.append("GARBLED_TEXT")
        return (
            "OCR_REQUIRED",
            [f"Phát hiện lỗi font/rỗng tại trang {', '.join(str(p) for p in garbled_pages)}; chỉ OCR đúng các trang này"],
            flags,
            [f"OCR_PAGES:{','.join(str(p) for p in garbled_pages)}"],
            estimates,
        )

    fname = str(doc.get("original_filename") or "").lower()
    if fname.endswith(".xlsx"):
        has_rows = any(s.get("row_start") is not None or "[Dòng " in str(s.get("content") or "") for s in sections)
        if not has_rows:
            estimates["needs_file_download"] = True
            estimates["estimated_bytes_download"] = int(doc.get("file_size_bytes") or 0)
            flags.append("XLSX_MISSING_ROWS")
            return "REEXTRACT_TEXT_ONLY", ["Tệp XLSX thiếu số dòng thật; cần đọc lại tệp gốc"], flags, ["REEXTRACT_TEXT_ONLY"], estimates

    # Missing vectors -> re-embed strictly from saved sections (0 OCR, 0 MinIO download!)
    if not qdrant_points:
        estimates["chunks_to_embed"] = len(sections)
        estimates["point_writes"] = len(sections)
        flags.append("MISSING_VECTORS")
        return "REEMBED_FROM_SECTIONS", ["Đã có sections tốt nhưng chưa có vector trong Qdrant"], flags, ["REEMBED_FROM_SECTIONS"], estimates

    # Check embedding fingerprint ONLY when points carry explicit mismatched fingerprints
    # (Missing legacy fingerprint alone does NOT justify blind full-store re-embedding!)
    if expected_provider and expected_model:
        explicit_mismatches = [
            p for p in qdrant_points
            if (p.get("payload") or {}).get("embedding_provider")
            and (p.get("payload") or {}).get("embedding_model")
            and (
                (p.get("payload") or {}).get("embedding_provider") != expected_provider
                or (p.get("payload") or {}).get("embedding_model") != expected_model
            )
        ]
        if explicit_mismatches:
            estimates["chunks_to_embed"] = len(qdrant_points)
            estimates["point_writes"] = len(qdrant_points)
            flags.append("EMBEDDING_MODEL_CHANGED")
            return (
                "REEMBED_FROM_SECTIONS",
                ["Khác mô hình/provider embedding đã xác minh; tính lại từ sections (không OCR lại)"],
                flags,
                ["REEMBED_FROM_SECTIONS"],
                estimates,
            )
        if any(not (p.get("payload") or {}).get("embedding_provider") for p in qdrant_points):
            flags.append("UNKNOWN_EMBEDDING_FINGERPRINT")

    if expected_dim is not None and doc.get("embedding_dim") is not None and int(doc["embedding_dim"]) != expected_dim:
        estimates["chunks_to_embed"] = len(qdrant_points)
        estimates["point_writes"] = len(qdrant_points)
        flags.append("EMBEDDING_DIM_MISMATCH")
        return "REEMBED_FROM_SECTIONS", [f"Lệch chiều vector ({doc['embedding_dim']} != {expected_dim})"], flags, ["REEMBED_FROM_SECTIONS"], estimates

    estimates["chunks_reusable"] = len(qdrant_points)

    # Payload provenance completeness check
    # Auxiliary AI_SUMMARY / METADATA points deliberately store section_id=None and stable_section_id='aux:...'.
    missing_source_kind = any(not (p.get("payload") or {}).get("source_kind") for p in qdrant_points)
    missing_section_id = any(
        (
            not (p.get("payload") or {}).get("section_id")
            if (p.get("payload") or {}).get("source_kind") not in {"AI_SUMMARY", "METADATA"}
            else not (p.get("payload") or {}).get("stable_section_id")
        )
        for p in qdrant_points
    )
    missing_workflow = any(not (p.get("payload") or {}).get("workflow_status") for p in qdrant_points)
    missing_validity_mode = any(not (p.get("payload") or {}).get("validity_mode") for p in qdrant_points)

    suspect_dates = False
    if eff_from and eff_to:
        try:
            d1 = datetime.fromisoformat(str(eff_from)[:10]).date()
            d2 = datetime.fromisoformat(str(eff_to)[:10]).date()
            if (d2 - d1).days > 1095:
                suspect_dates = True
                flags.append("SUSPECT_WIDE_DATE_SPAN")
        except ValueError:
            suspect_dates = True
            flags.append("INVALID_DATE_VALUE")

    if missing_source_kind:
        flags.append("MISSING_SOURCE_KIND")
    if missing_section_id:
        flags.append("MISSING_SECTION_ID")
    if doc.get("review_status") in {None, "LEGACY_UNVERIFIED"} and schema_has_004:
        flags.append("NEEDS_HUMAN_REVIEW")

    # Optional opt-in derived-data candidates (0 vector writes!)
    needs_structure = bool(scan_structure and not has_structure_nodes and _has_broken_headings_or_clauses(sections))
    needs_relations = bool(scan_relations and not has_relations and _has_relation_candidates(sections))
    if (needs_structure or needs_relations) and not schema_has_005:
        flags.append("REQUIRES_MIGRATION_005")

    if missing_source_kind or missing_section_id or missing_workflow or missing_validity_mode:
        estimates["point_writes"] = len(qdrant_points)
        sub_actions.append("PAYLOAD_ONLY")
        if needs_relations:
            sub_actions.append("RELATIONS_ONLY")
        if needs_structure:
            sub_actions.append("STRUCTURE_ONLY")
        reasons.append("Vector hiện có hợp lệ nhưng thiếu trường payload lọc mới (source_kind/workflow_status/validity_mode/section_id)")
        return "PAYLOAD_ONLY", reasons, flags, sub_actions, estimates

    if suspect_dates:
        return "METADATA_REVIEW_ONLY", ["Khoảng ngày hiệu lực có dấu hiệu rộng (>3 năm), cần rà soát đề xuất"], flags, ["METADATA_REVIEW_ONLY"], estimates

    if needs_relations:
        sub_actions.append("RELATIONS_ONLY")
        if needs_structure:
            sub_actions.append("STRUCTURE_ONLY")
            return "RELATIONS_ONLY", ["Phát hiện cả bằng chứng viện dẫn/sửa đổi và cấu trúc điều khoản cần chuẩn hóa; giữ 1 quyết định chính và đủ tác vụ con (0 vector write)"], flags, sub_actions, estimates
        return "RELATIONS_ONLY", ["Có bằng chứng viện dẫn/sửa đổi rõ ràng từ chữ đã lưu; chỉ bổ sung đề xuất quan hệ (0 vector write)"], flags, sub_actions, estimates

    if needs_structure:
        sub_actions.append("STRUCTURE_ONLY")
        return "STRUCTURE_ONLY", ["Có cấu trúc điều khoản hoặc tiêu đề cần chuẩn hóa từ chữ đã lưu; chỉ tạo dữ liệu dẫn xuất (0 vector write)"], flags, sub_actions, estimates

    return "KEEP_AS_IS", ["Dữ liệu, sections và vector đã đáp ứng yêu cầu — giữ nguyên hoàn toàn"], flags, [], estimates


def collect_inventory(args: argparse.Namespace) -> dict[str, Any]:
    """Read-only inventory. Partial results are diagnostic only, never authorization to apply."""
    unverified_components: list[str] = []
    pg_conn = _connect_pg_readonly(args.postgres_dsn)
    try:
        doc_cols = _detect_columns(pg_conn, "documents", "documents")
        sec_cols = _detect_columns(pg_conn, "documents", "document_sections")
        missing_meta_cols = [c for c in SOURCE_METADATA_FIELDS if c not in doc_cols]
        if missing_meta_cols:
            unverified_components.append("postgres_schema")
        schema_has_004 = "workflow_status" in doc_cols and "validity_mode" in doc_cols
        schema_has_005 = (
            pg_conn.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_schema='documents' AND table_name='document_relations'"
            ).fetchone()
            is not None
        )

        select_parts = [
            "id::text AS id",
            "original_filename",
            "category",
            "access_scope",
            "status",
            "minio_bucket",
            "minio_object_key",
            "needs_ocr",
            "ocr_used",
            "file_size_bytes",
        ]
        for opt in (
            "document_code", "document_type", "issued_date", "effective_from", "effective_to",
            "validity_note", "validity_mode", "workflow_status", "review_status",
            "version_number", "active_index_version", "pending_index_version", "content_hash",
            "embedding_provider", "embedding_model", "embedding_dim",
            "manual_locked_fields", "sections_manually_edited", "scope_review_required",
            "error_message",
        ):
            if opt in doc_cols:
                select_parts.append(opt)

        docs = pg_conn.execute(
            f"SELECT {', '.join(select_parts)} FROM documents.documents ORDER BY created_at ASC, id ASC"
        ).fetchall()

        sec_select = ["id::text AS id", "document_id::text AS document_id", "location", "heading", "content"]
        for opt in ("stable_section_id", "source_kind", "version_number", "page_number", "sheet_name", "row_start", "row_end", "content_hash"):
            if opt in sec_cols:
                sec_select.append(opt)
        all_secs = pg_conn.execute(
            f"SELECT {', '.join(sec_select)} FROM documents.document_sections ORDER BY document_id, section_order ASC"
        ).fetchall()

        node_stable_ids_by_doc: dict[str, set[str]] = {}
        rel_counts_by_doc: dict[str, int] = {}
        if schema_has_005:
            for r in pg_conn.execute(
                "SELECT document_id::text AS did, stable_node_id FROM documents.document_structure_nodes"
            ).fetchall():
                node_stable_ids_by_doc.setdefault(r["did"], set()).add(r["stable_node_id"])
            rel_counts_by_doc = {
                r["did"]: int(r["cnt"])
                for r in pg_conn.execute(
                    "SELECT source_document_id::text AS did, COUNT(*)::int AS cnt FROM documents.document_relations GROUP BY source_document_id"
                ).fetchall()
            }
    finally:
        pg_conn.close()

    secs_by_doc: dict[str, list[dict[str, Any]]] = {}
    for s in all_secs:
        secs_by_doc.setdefault(s["document_id"], []).append(dict(s))

    # Read-only Qdrant scroll
    qdrant_status = "ok"
    qdrant_vector_size: int | None = None
    points_by_doc: dict[str, list[dict[str, Any]]] = {}
    total_qdrant_points = 0
    try:
        qclient = _connect_qdrant(args.qdrant_host, args.qdrant_port)
        if qclient.collection_exists(args.qdrant_collection):
            info = qclient.get_collection(args.qdrant_collection)
            qdrant_vector_size = getattr(info.config.params.vectors, "size", None)
            offset = None
            offsets = set()
            while True:
                if offset in offsets:
                    raise ValueError("Qdrant scroll lặp offset.")
                offsets.add(offset)
                recs, offset = qclient.scroll(
                    collection_name=args.qdrant_collection,
                    limit=250,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )
                for r in recs:
                    pl = dict(r.payload or {})
                    did = str(pl.get("document_id") or "")
                    points_by_doc.setdefault(did, []).append({"id": str(r.id), "payload": pl})
                    total_qdrant_points += 1
                if offset is None:
                    break
        else:
            qdrant_status = "collection_missing"
            unverified_components.append("qdrant")
    except Exception as exc:
        qdrant_status = f"error:{type(exc).__name__}"
        unverified_components.append("qdrant")

    # Read-only MinIO stat_object (never downloads file contents!)
    try:
        minio_client = _connect_minio(args.minio_endpoint, args.minio_user, args.minio_password, args.minio_secure)
        minio_status = "ok" if minio_client else "unknown_skipped"
    except Exception as exc:
        minio_client = None
        minio_status = f"error:{type(exc).__name__}"
    if not minio_client:
        unverified_components.append("minio")

    # Duplicate hash detection (NEVER deletes or merges!)
    hash_counts: dict[str, int] = {}
    doc_hashes: dict[str, str] = {}
    for d in docs:
        h = d.get("content_hash")
        if not h:
            d_secs = secs_by_doc.get(d["id"], [])
            if d_secs:
                h = _short_hash("\n".join(_normalize_text(s.get("content", "")) for s in d_secs))
        if h:
            doc_hashes[d["id"]] = h
            hash_counts[h] = hash_counts.get(h, 0) + 1

    action_counts = {a: 0 for a in PRIMARY_ACTIONS}
    flag_counts: dict[str, int] = {}
    items: list[dict[str, Any]] = []
    total_pages_ocr = 0
    total_chunks_embed = 0
    total_chunks_reusable = 0
    total_point_writes = 0
    total_downloads = 0
    total_download_bytes = 0
    minio_verified_ok = 0
    doc_id_set = {d["id"] for d in docs}

    for d in docs:
        did = d["id"]
        minio_exists: bool | None = None
        minio_etag: str | None = None
        etag_is_multipart = False
        if minio_client is not None:
            try:
                stat = minio_client.stat_object(d["minio_bucket"], d["minio_object_key"])
                minio_exists = True
                etag = str(getattr(stat, "etag", "") or "")
                minio_etag = etag or None
                etag_is_multipart = "-" in etag
                if not minio_etag or getattr(stat, "size", d["file_size_bytes"]) != d["file_size_bytes"]:
                    minio_status = "missing_etag_or_size_mismatch"
                else:
                    minio_verified_ok += 1
            except Exception as exc:
                err_s = str(exc)
                if "NoSuchKey" in err_s or "NoSuchBucket" in err_s:
                    minio_exists = False
                    minio_status = "object_missing"
                else:
                    minio_exists = None
                    minio_status = f"partial_error:{type(exc).__name__}"
                    if "minio" not in unverified_components:
                        unverified_components.append("minio")

        is_dup = bool(doc_hashes.get(did) and hash_counts.get(doc_hashes[did], 0) > 1)
        d_pts = points_by_doc.get(did, [])
        d_secs = secs_by_doc.get(did, [])
        # Completeness check: compare exact derived stable_node_ids (NEVER skip just because 1 unrelated manual node exists!)
        struct_complete = False
        if schema_has_005 and node_stable_ids_by_doc.get(did):
            try:
                from app.services.structure_analyzer import build_logical_structure_nodes
                expected_nodes = build_logical_structure_nodes(did, int(d.get("version_number") or 1), d_secs)
                expected_ids = {n["stable_node_id"] for n in expected_nodes if n.get("stable_node_id")}
                if expected_ids and expected_ids.issubset(node_stable_ids_by_doc[did]):
                    struct_complete = True
            except Exception:
                struct_complete = False
        rel_complete = False
        if schema_has_005 and rel_counts_by_doc.get(did, 0) > 0:
            try:
                from app.services.relation_extractor import extract_relations_from_sections
                expected_rel_cnt = len(
                    extract_relations_from_sections(
                        d_secs,
                        own_doc_code=d.get("document_code"),
                        own_effective_from=str(d["effective_from"]) if d.get("effective_from") else None,
                    )
                )
                rel_complete = rel_counts_by_doc[did] >= expected_rel_cnt
            except Exception:
                rel_complete = False
        action, reasons, flags, sub_actions, est = classify_document(
            dict(d),
            sections=d_secs,
            qdrant_points=d_pts,
            qdrant_status=qdrant_status,
            minio_exists=minio_exists,
            has_duplicate_hash=is_dup,
            expected_provider=args.expected_embedding_provider,
            expected_model=args.expected_embedding_model,
            expected_dim=args.expected_embedding_dim or qdrant_vector_size,
            schema_has_004=schema_has_004,
            schema_has_005=schema_has_005,
            has_structure_nodes=struct_complete,
            has_relations=rel_complete,
            scan_relations=bool(getattr(args, "scan_relations", False)),
            scan_structure=bool(getattr(args, "scan_structure", False)),
        )
        action_counts[action] += 1
        for fl in flags:
            flag_counts[fl] = flag_counts.get(fl, 0) + 1
        total_pages_ocr += est["pages_to_ocr"]
        total_chunks_embed += est["chunks_to_embed"]
        total_chunks_reusable += est["chunks_reusable"]
        total_point_writes += est["point_writes"]
        if est["needs_file_download"]:
            total_downloads += 1
            total_download_bytes += est["estimated_bytes_download"]

        pts_by_ver: dict[str, int] = {}
        active_point_ids: list[str] = []
        staged_point_ids: list[str] = []
        active_serving_versions: set[int] = set()
        point_digests: dict[str, str] = {}
        for pt in d_pts:
            pl = pt.get("payload") or {}
            pt_id = str(pt["id"])
            vk_int = int(pl.get("index_version") or 1)
            vk = str(vk_int)
            pts_by_ver[vk] = pts_by_ver.get(vk, 0) + 1
            is_active = pl.get("is_active_version") is not False
            if is_active:
                active_point_ids.append(pt_id)
                active_serving_versions.add(vk_int)
            else:
                staged_point_ids.append(pt_id)
            # Hash the actual payload, including text even when its stored hash is stale.
            point_digests[pt_id] = _canonical_sha256(pl)
        section_hashes = [
            [
                str(s.get("stable_section_id") or s.get("id")),
                _canonical_sha256(s),
                str(s.get("source_kind") or "EXTRACTED_TEXT"),
            ]
            for s in d_secs
        ]

        # Redacted item: NO raw document text, NO student info, NO sensitive filenames!
        items.append(
            {
                "document_id": did,
                "status": d["status"],
                "workflow_status": d.get("workflow_status") or "LEGACY_UNKNOWN",
                "review_status": d.get("review_status") or "LEGACY_UNVERIFIED",
                "version_number": int(d.get("version_number") or 1),
                "active_index_version": int(d.get("active_index_version") or 1),
                "pending_index_version": d.get("pending_index_version"),
                "access_scope": d["access_scope"],
                **_source_metadata_hashes(d),
                "minio_bucket": d["minio_bucket"],
                "minio_object_key": d["minio_object_key"],
                "minio_etag": minio_etag,
                "file_ext": Path(d.get("original_filename") or "").suffix.lower(),
                "file_size_bytes": int(d.get("file_size_bytes") or 0),
                "content_hash": doc_hashes.get(did),
                "section_count": len(d_secs),
                "section_hashes": section_hashes,
                "qdrant_point_count": len(d_pts),
                "qdrant_points_by_version": pts_by_ver,
                "active_point_ids": sorted(active_point_ids),
                "staged_point_ids": sorted(staged_point_ids),
                "active_serving_versions": sorted(active_serving_versions),
                "point_digests": point_digests,
                "embedding_fingerprint": {
                    "provider": d.get("embedding_provider"),
                    "model": d.get("embedding_model"),
                    "dim": d.get("embedding_dim"),
                },
                "manual_locked_fields": list(d.get("manual_locked_fields") or []),
                "sections_manually_edited": bool(d.get("sections_manually_edited", False)),
                "minio_exists": minio_exists,
                "etag_is_multipart": etag_is_multipart,
                "has_existing_error": bool(d.get("error_message")),
                "primary_action": action,
                "sub_actions": sub_actions,
                "auto_apply_allowed": action not in {"METADATA_REVIEW_ONLY", "CONFLICT_OR_DUPLICATE", "SKIP_ACTIVE_JOB", "MISSING_SOURCE_MANUAL", "NEEDS_REVIEW"},
                "flags": flags,
                "reasons": reasons,
                "estimates": est,
                "rollback_plan": "KEEP_PREVIOUS_VERSION_AND_CHECKPOINT" if action in MUTATING_ACTIONS else "NONE",
            }
        )

    orphan_doc_ids = sorted(did for did in points_by_doc if did.strip() and did not in doc_id_set)
    anonymous_points = sum(len(pts) for did, pts in points_by_doc.items() if not did.strip())
    orphan_points = total_qdrant_points - sum(it["qdrant_point_count"] for it in items)
    if minio_verified_ok != len(docs):
        unverified_components.append("minio")
    rbmq_info = _check_rabbitmq_queue(args)
    if rbmq_info.get("status") != "ok" or any(
        type(rbmq_info.get(k)) is not int or rbmq_info[k] < 0
        for k in ("messages_ready", "messages_unacknowledged")
    ):
        unverified_components.append("rabbitmq")

    target_db = _target_db(args.postgres_dsn)
    protected_ids = sorted(doc_id_set)
    expected_count = getattr(args, "expected_doc_count", None)
    count_mismatch = expected_count is not None and len(docs) != expected_count
    mutating_total = sum(action_counts[a] for a in MUTATING_ACTIONS)
    repair_actions = frozenset({"PAYLOAD_ONLY", "REEMBED_FROM_SECTIONS", "REEXTRACT_TEXT_ONLY", "OCR_REQUIRED"})
    repair_total = sum(action_counts[a] for a in repair_actions)
    circuit_breaker = len(docs) >= 20 and (
        (action_counts["KEEP_AS_IS"] == 0 and mutating_total == len(docs))
        or repair_total >= max(20, int(len(docs) * 0.90))
    )

    apply_block_reasons: list[str] = []
    if missing_meta_cols:
        apply_block_reasons.append(f"Bảng documents thiếu cột metadata bắt buộc: {missing_meta_cols}.")
    if not target_db or not args.qdrant_collection:
        apply_block_reasons.append("Thiếu DB hoặc collection đích.")
    if not protected_ids or len(protected_ids) != len(docs):
        apply_block_reasons.append("Danh sách ID trống hoặc có ID trùng.")
    if count_mismatch:
        apply_block_reasons.append(f"Số tài liệu quan sát ({len(docs)}) khác mốc kỳ vọng ({expected_count}).")
    if qdrant_status != "ok":
        apply_block_reasons.append(f"Qdrant chưa xác minh được ({qdrant_status}).")
    if minio_status != "ok" or minio_verified_ok != len(docs):
        apply_block_reasons.append(f"MinIO chưa xác minh đủ file ({minio_status}, {minio_verified_ok}/{len(docs)}).")
    if orphan_points:
        apply_block_reasons.append(f"Qdrant có {orphan_points} point mồ côi, {anonymous_points} thiếu document_id.")
    apply_block_reasons.extend(_queue_issues(rbmq_info))
    if any(d["status"] not in {"INDEXED", "FAILED"} or d.get("pending_index_version") is not None for d in docs):
        apply_block_reasons.append("PostgreSQL có job chờ, đang xử lý hoặc không rõ trạng thái.")
    if circuit_breaker:
        apply_block_reasons.append("Cầu chì an toàn: 100% tài liệu đều bị xếp nhóm sửa — cần kiểm tra bộ phân loại trước khi chạy.")

    run_id = f"plan-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    head = _git_head_sha()
    if not head or head == "unknown":
        apply_block_reasons.append("Không xác định được Git HEAD.")
    report = {
        "generated_at": _utc_now_iso(),
        "run_id": run_id,
        "git_commit": head,
        "config_version": CONFIG_VERSION,
        "mode": "dry-run-readonly",
        "apply_allowed": len(apply_block_reasons) == 0,
        "apply_block_reasons": apply_block_reasons,
        "mass_classification_circuit_breaker": circuit_breaker,
        "unverified_components": sorted(set(unverified_components)),
        "target": {
            "postgres_db": target_db,
            "qdrant_collection": args.qdrant_collection,
            "rabbitmq_queue": getattr(args, "rabbitmq_queue", None),
            "minio_buckets": sorted({it["minio_bucket"] for it in items if it.get("minio_bucket")}),
            "qdrant_vector_size": qdrant_vector_size,
            "schema_has_004": schema_has_004,
            "schema_has_005": schema_has_005,
            "qdrant_status": qdrant_status,
            "minio_status": minio_status,
            "minio_verified_ok_count": minio_verified_ok,
            "rabbitmq_status": rbmq_info,
        },
        "totals": {
            "expected_documents": expected_count,
            "documents": len(docs),
            "sum_primary_actions": sum(action_counts.values()),
            "mutating_documents": mutating_total,
            "sum_versions": sum(int(d.get("version_number") or 1) for d in docs),
            "sections": len(all_secs),
            "qdrant_points": total_qdrant_points,
            "orphan_qdrant_doc_ids": len(orphan_doc_ids),
            "orphan_qdrant_points": orphan_points,
            "missing_document_id_points": anonymous_points,
            "estimated_files_to_download": total_downloads,
            "estimated_download_bytes": total_download_bytes,
            "estimated_pages_to_ocr": total_pages_ocr,
            "estimated_chunks_to_embed": total_chunks_embed,
            "estimated_chunks_reusable": total_chunks_reusable,
            "estimated_point_writes": total_point_writes,
        },
        "protected_ids": protected_ids,
        "action_counts": action_counts,
        "flag_counts": flag_counts,
        "orphan_qdrant_doc_ids_sample": orphan_doc_ids[:50],
        "items": items,
    }
    report["manifest_checksum"] = _manifest_checksum(report)
    report["plan_checksum"] = _plan_checksum(report)
    return report


def _write_report(report: dict[str, Any], out_dir: Path, prefix: str) -> tuple[Path, Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    json_path = out_dir / f"{prefix}_{ts}.json"
    csv_path = out_dir / f"{prefix}_{ts}.csv"
    md_path = out_dir / f"{prefix}_{ts}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "document_id", "primary_action", "sub_actions", "status", "workflow_status",
                "access_scope", "version_number", "active_index_version", "section_count",
                "qdrant_point_count", "minio_exists", "etag_is_multipart", "flags", "reasons",
                "pages_to_ocr", "chunks_to_embed", "chunks_reusable", "point_writes", "rollback_plan",
            ],
        )
        writer.writeheader()
        for it in report["items"]:
            est = it["estimates"]
            writer.writerow(
                {
                    "document_id": it["document_id"],
                    "primary_action": it["primary_action"],
                    "sub_actions": ";".join(it.get("sub_actions") or []),
                    "status": it["status"],
                    "workflow_status": it["workflow_status"],
                    "access_scope": it["access_scope"],
                    "version_number": it["version_number"],
                    "active_index_version": it["active_index_version"],
                    "section_count": it["section_count"],
                    "qdrant_point_count": it["qdrant_point_count"],
                    "minio_exists": it["minio_exists"],
                    "etag_is_multipart": it.get("etag_is_multipart", False),
                    "flags": ";".join(it["flags"]),
                    "reasons": " | ".join(it["reasons"]),
                    "pages_to_ocr": est["pages_to_ocr"],
                    "chunks_to_embed": est["chunks_to_embed"],
                    "chunks_reusable": est["chunks_reusable"],
                    "point_writes": est["point_writes"],
                    "rollback_plan": it.get("rollback_plan", "NONE"),
                }
            )

    t = report["totals"]
    lines = [
        f"# Báo cáo {prefix} (chỉ đọc) — {report['generated_at']}",
        "",
        f"- **Môi trường DB:** `{report['target']['postgres_db']}`",
        f"- **Collection Qdrant:** `{report['target']['qdrant_collection']}` (status: `{report['target']['qdrant_status']}`)",
        f"- **Git commit:** `{report['git_commit']}` | **Config:** `{report['config_version']}`",
        f"- **Run ID:** `{report['run_id']}`",
        f"- **Manifest checksum:** `{report['manifest_checksum']}`",
        f"- **Plan checksum:** `{report['plan_checksum']}`",
        f"- **Được phép apply:** `{report['apply_allowed']}`",
        f"- **Thành phần chưa xác minh:** `{', '.join(report['unverified_components']) or 'Không'}`",
        "",
        "## Tổng quan",
        f"- Tài liệu quan sát: **{t['documents']}** (kỳ vọng: `{t['expected_documents']}`)",
        f"- Tổng các nhóm hành động: **{t['sum_primary_actions']}** (cần thao tác: **{t['mutating_documents']}**)",
        f"- Sections: **{t['sections']}** | Qdrant points: **{t['qdrant_points']}** (orphan: `{t['orphan_qdrant_points']}`)",
        f"- Ước tính tải file: **{t['estimated_files_to_download']}** ({t['estimated_download_bytes']} bytes)",
        f"- Ước tính OCR: **{t['estimated_pages_to_ocr']} trang** | Embed mới: **{t['estimated_chunks_to_embed']} đoạn** | Tái dùng: **{t['estimated_chunks_reusable']} đoạn** | Ghi point: **{t['estimated_point_writes']}**",
        "",
        "## Phân nhóm hành động chính",
        "| Quyết định | Số tài liệu |",
        "|---|---|",
        *[f"| `{k}` | {v} |" for k, v in report["action_counts"].items()],
        "",
    ]
    if report["apply_block_reasons"]:
        lines.append("## Lý do khóa ghi")
        lines.extend(f"- {r}" for r in report["apply_block_reasons"])
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, csv_path, md_path


def _verify_backup_manifest(manifest_path: str) -> dict[str, Any]:
    path = Path(manifest_path)
    if not path.is_file():
        raise SystemExit(f"Từ chối ghi: không tìm thấy backup manifest '{manifest_path}'.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("restore_verified") is not True:
        raise SystemExit("Từ chối ghi: backup manifest chưa có 'restore_verified': true sau diễn tập khôi phục cô lập.")
    files = data.get("files") or []
    if not files:
        raise SystemExit("Từ chối ghi: backup manifest không liệt kê tệp sao lưu nào.")
    kinds_found: set[str] = set()
    for entry in files:
        kind = str(entry.get("kind") or "").strip().lower()
        fp = Path(entry.get("path", ""))
        if not fp.is_file() or fp.stat().st_size <= 0:
            raise SystemExit(f"Từ chối ghi: tệp sao lưu '{fp}' không tồn tại hoặc rỗng.")
        expected_sha = entry.get("sha256")
        if not expected_sha:
            raise SystemExit(f"Từ chối ghi: tệp sao lưu '{fp}' thiếu sha256 bắt buộc.")
        h = hashlib.sha256(fp.read_bytes()).hexdigest()
        if h != expected_sha:
            raise SystemExit(f"Từ chối ghi: checksum tệp sao lưu '{fp}' không khớp.")
        if kind == "qdrant_snapshot" or fp.suffix.lower() == ".json":
            if kind == "qdrant_snapshot" and not fp.name.lower().endswith(".snapshot"):
                raise SystemExit(
                    f"Từ chối ghi: snapshot Qdrant '{fp}' phải là tệp nhị phân .snapshot thật (không chấp nhận metadata .json)."
                )
        if kind:
            kinds_found.add(kind)
    missing_kinds = {"postgres_dump", "qdrant_snapshot", "minio_backup"} - kinds_found
    if missing_kinds:
        raise SystemExit(f"Từ chối ghi: backup manifest thiếu thành phần bắt buộc: {sorted(missing_kinds)}.")
    return data


def _load_allowlist(args: argparse.Namespace) -> set[str]:
    ids: set[str] = set()
    if getattr(args, "doc_ids", ""):
        ids.update(x.strip() for x in args.doc_ids.split(",") if x.strip())
    if getattr(args, "allow_ids_file", None):
        p = Path(args.allow_ids_file)
        if not p.is_file():
            raise SystemExit(f"Từ chối ghi: không tìm thấy allow-ids-file '{p}'.")
        for ln in p.read_text(encoding="utf-8").splitlines():
            s = ln.strip()
            if s and not s.startswith("#"):
                ids.add(s)
    if not ids:
        raise SystemExit(
            "Từ chối ghi: bắt buộc phải chỉ định danh sách ID không rỗng qua --doc-ids hoặc --allow-ids-file (rỗng KHÔNG có nghĩa là tất cả)."
        )
    return ids


def apply_plan(args: argparse.Namespace) -> dict[str, Any]:
    """Execute an approved subset of a verified plan with hard budgets, drift checks, and lossless checkpoints."""
    if not (args.apply and args.plan_file and args.confirm_env and args.backup_manifest):
        raise SystemExit(
            "Từ chối ghi: cần đủ --apply, --plan-file <path>, --backup-manifest <path> và --confirm-env <expected_db_name>."
        )

    plan_path = Path(args.plan_file)
    if not plan_path.is_file():
        raise SystemExit(f"Từ chối ghi: không tìm thấy plan file '{plan_path}'.")
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise SystemExit("Từ chối ghi: không đọc được JSON của kế hoạch.") from None
    if not isinstance(plan, dict):
        raise SystemExit("Từ chối ghi: định dạng kế hoạch không hợp lệ.")

    current_head = _git_head_sha()
    if not current_head or current_head == "unknown" or not plan.get("git_commit"):
        raise SystemExit("Từ chối ghi: không xác định được HEAD hoặc git_commit.")
    if plan["git_commit"] != current_head:
        raise SystemExit("Từ chối ghi: commit của plan khác HEAD, phải lập lại kế hoạch.")

    target_db = _target_db(args.postgres_dsn)
    plan_target = plan.get("target") or {}
    if not target_db or args.confirm_env != target_db or plan_target.get("postgres_db") != target_db:
        raise SystemExit("Từ chối ghi: DB đích, --confirm-env và kế hoạch không khớp.")
    if not args.qdrant_collection or plan_target.get("qdrant_collection") != args.qdrant_collection:
        raise SystemExit("Từ chối ghi: collection Qdrant không khớp kế hoạch.")
    _verify_backup_manifest(args.backup_manifest)
    allowed_ids = _load_allowlist(args)
    for key in ("manifest_checksum", "plan_checksum"):
        if not plan.get(key):
            raise SystemExit(f"Từ chối ghi: thiếu {key}.")
    if plan["plan_checksum"] != _plan_checksum(plan):
        raise SystemExit("Từ chối ghi: plan_checksum không khớp.")
    if plan.get("config_version") != CONFIG_VERSION:
        raise SystemExit("Từ chối ghi: config_version khác, hãy lập kế hoạch mới.")
    if plan["manifest_checksum"] != _manifest_checksum(plan):
        raise SystemExit("Từ chối ghi: manifest_checksum không khớp.")
    if plan.get("apply_allowed") is not True or plan.get("apply_block_reasons") or plan.get("unverified_components") != []:
        reasons = plan.get("apply_block_reasons") or ["thiếu xác nhận apply_allowed"]
        raise SystemExit(f"Từ chối ghi: {'; '.join(reasons)}")

    # Check IDs are all inside plan before accessing any live service.
    plan_issues = []
    plan_by_id = _index_report(plan, "plan", plan_issues)
    if plan_issues:
        raise SystemExit(f"Từ chối ghi: {'; '.join(plan_issues[:12])}")
    out_of_scope = sorted(allowed_ids - set(plan_by_id.keys()))
    if out_of_scope:
        raise SystemExit(f"Từ chối ghi: có ID ngoài kế hoạch: {out_of_scope[:10]}.")

    if (args.resume or args.retry_failed_only) and not args.run_id:
        raise SystemExit("Từ chối ghi: tiếp tục cần --run-id của lần chạy trước.")
    if args.retry_failed_only and not args.resume:
        raise SystemExit("Từ chối ghi: --retry-failed-only cần --resume.")
    run_id = args.run_id or f"upg-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    max_batch = PILOT_MAX_DOCS if args.pilot else SUBSEQUENT_BATCH_MAX_DOCS
    doc_budget = min(max_batch, max(1, int(args.max_docs or max_batch)))
    budget = {
        "docs": doc_budget,
        "ocr_pages": max(0, int(args.max_ocr_pages)),
        "embed_chunks": max(0, int(args.max_embed_chunks)),
        "model_calls": max(0, int(args.max_model_calls)),
        "point_writes": max(0, int(args.max_point_writes)),
    }
    spent = {"docs": 0, "ocr_pages": 0, "embed_chunks": 0, "model_calls": 0, "point_writes": 0}

    if args.max_docs <= 0 or len(allowed_ids) > doc_budget:
        raise SystemExit(f"Từ chối ghi: danh sách vượt giới hạn {doc_budget} ID.")
    if args.pilot:
        if not plan_target.get("schema_has_005"):
            raise SystemExit("Từ chối ghi: chưa xác minh được schema 005 cho pilot.")
        if any(budget[k] for k in budget if k != "docs"):
            raise SystemExit("Từ chối ghi: pilot yêu cầu ngân sách OCR, embedding, model và point bằng 0.")
        for did in allowed_ids:
            item = plan_by_id[did]
            actions = {item["primary_action"], *item["sub_actions"]}
            if item["auto_apply_allowed"] and actions - PILOT_ACTIONS:
                raise SystemExit("Từ chối ghi: pilot chỉ cho phép STRUCTURE_ONLY và RELATIONS_ONLY.")

    # Re-read all stores before opening the write connection, including on resume.
    live = collect_inventory(args)
    reasons = list(live.get("apply_block_reasons") or [])
    if live.get("git_commit") != current_head:
        reasons.append("HEAD thay đổi sau khi đọc kế hoạch")
    if live.get("apply_allowed") is not True and not reasons:
        reasons.append("kiểm kê lại không cho phép ghi")
    # Explicit re-embedding/payload work may have left staged points. Structural
    # batches, including resumes, must match the complete point inventory.
    exceptions = {}
    if not args.pilot:
        for did in allowed_ids:
            action = plan_by_id[did]["primary_action"]
            if action == "REEMBED_FROM_SECTIONS" and args.include_reembed and args.resume:
                exceptions[did] = {"qdrant_point_count", "qdrant_points_by_version", "staged_point_ids", "point_digests"}
            elif action == "PAYLOAD_ONLY" and args.resume:
                exceptions[did] = {"point_digests"}
    reasons.extend(_reconcile(plan, live, exceptions, baseline_items=plan_by_id))
    if reasons:
        raise SystemExit(f"Từ chối ghi sau kiểm kê lại: {'; '.join(reasons[:12])}")

    pg_conn = _connect_pg_rw(args.postgres_dsn)
    qclient = _connect_qdrant(args.qdrant_host, args.qdrant_port)
    processed = 0
    succeeded = 0
    failed = 0
    skipped = 0
    details: list[dict[str, Any]] = []

    try:
        cp_rows = pg_conn.execute(
            "SELECT document_id, status, attempts, input_hash, plan_checksum, COALESCE(evidence, '{}'::jsonb) AS evidence FROM documents.upgrade_checkpoints WHERE run_id = %s",
            (run_id,),
        ).fetchall()
        existing_cp = {r["document_id"]: dict(r) for r in cp_rows}
        # Accumulate prior spent budgets on --resume so restarts NEVER reset limits!
        if cp_rows and not args.resume:
            raise SystemExit("Từ chối ghi: run-id đã tồn tại, cần --resume.")
        if args.resume:
            if not cp_rows or len(allowed_ids | existing_cp.keys()) > doc_budget:
                raise SystemExit("Từ chối resume: thiếu checkpoint hoặc vượt giới hạn ID.")
            for r in cp_rows:
                if r["plan_checksum"] != plan["plan_checksum"] or r["status"] not in {"SUCCEEDED", "SKIPPED", "FAILED"}:
                    raise SystemExit("Từ chối resume: checkpoint khác plan hoặc trạng thái chưa xác định.")
                prev_spent = (r.get("evidence") or {}).get("spent") or {}
                for k in spent:
                    value = prev_spent.get(k)
                    if type(value) is not int or value < 0:
                        raise SystemExit("Từ chối resume: không rõ ngân sách đã dùng.")
                    spent[k] += value
                    if spent[k] > budget[k]:
                        raise SystemExit(f"Từ chối resume: đã vượt ngân sách {k}.")

        all_headers = pg_conn.execute(
            """
            SELECT id::text AS id, title, document_code, issued_date, issuing_body,
                   effective_from, effective_to,
                   access_scope, COALESCE(workflow_status, 'PUBLISHED') AS workflow_status
            FROM documents.documents
            """
        ).fetchall()
        # Relation resolution also uses headers outside the selected batch.
        for header in all_headers:
            if not _metadata_matches(plan_by_id.get(header["id"], {}), header):
                raise SystemExit(f"Từ chối ghi: metadata doc={header['id']} đã thay đổi.")
        resolve_rel_target = _load_resolve_relation_target()

        candidates = [plan_by_id[did] for did in sorted(allowed_ids)]

        for it in candidates:
            did = it["document_id"]
            action = it["primary_action"]
            sub_actions = list(it.get("sub_actions") or [action])
            cp = existing_cp.get(did)
            if args.retry_failed_only and (not cp or cp["status"] != "FAILED"):
                skipped += 1
                continue
            if args.resume and cp and cp["status"] in {"SUCCEEDED", "SKIPPED"}:
                skipped += 1
                continue
            if action == "KEEP_AS_IS":
                skipped += 1
                details.append({"document_id": did, "action": action, "status": "SKIPPED", "reason": "KEEP_AS_IS"})
                continue
            if action in {"METADATA_REVIEW_ONLY", "CONFLICT_OR_DUPLICATE"} or it.get("auto_apply_allowed") is False:
                skipped += 1
                details.append({"document_id": did, "action": action, "status": "SKIPPED", "reason": f"EXCLUDED_FROM_AUTO_APPLY:{action}"})
                continue
            if action not in MUTATING_ACTIONS:
                skipped += 1
                details.append({"document_id": did, "action": action, "status": "SKIPPED", "reason": f"Non-auto action {action}"})
                continue
            if spent["docs"] >= budget["docs"]:
                skipped += 1
                details.append({"document_id": did, "action": action, "status": "SKIPPED", "reason": "MAX_DOCS_BUDGET_REACHED"})
                continue

            doc = pg_conn.execute(
                """
                SELECT id::text AS id, title, category, document_type, document_code,
                       access_scope, status, COALESCE(workflow_status, 'PUBLISHED') AS workflow_status,
                       COALESCE(review_status, 'LEGACY_UNVERIFIED') AS review_status,
                       issued_date, effective_from, effective_to, validity_mode,
                       COALESCE(version_number, 1) AS version_number,
                       COALESCE(active_index_version, 1) AS active_index_version,
                       content_hash, COALESCE(manual_locked_fields, '[]'::jsonb) AS manual_locked_fields
                FROM documents.documents WHERE id::text = %s FOR SHARE
                """,
                (did,),
            ).fetchone()
            if not doc:
                raise SystemExit(f"Từ chối ghi: không còn doc={did}.")

            # Pre-write drift guard
            if (
                int(doc["version_number"]) != int(it["version_number"])
                or int(doc["active_index_version"]) != int(it["active_index_version"])
                or doc["access_scope"] != it["access_scope"]
                or doc["workflow_status"] != it["workflow_status"]
                or doc["status"] != it["status"]
                or not _metadata_matches(it, doc)
            ):
                raise SystemExit(f"Từ chối ghi: trạng thái doc={did} đã thay đổi.")

            # Enforce explicit budgets for expensive operations BEFORE touching external services
            est = it.get("estimates") or {}
            if action == "OCR_REQUIRED":
                needed_pages = int(est.get("pages_to_ocr") or 1)
                if spent["ocr_pages"] + needed_pages > budget["ocr_pages"]:
                    raise SystemExit(
                        f"Từ chối chạy OCR cho {did}: vượt ngân sách --max-ocr-pages ({spent['ocr_pages']}+{needed_pages} > {budget['ocr_pages']})."
                    )
                if not args.allow_minio_download:
                    raise SystemExit(f"Từ chối tải tệp gốc cho {did}: cần cờ --allow-minio-download và OCR worker.")
                raise SystemExit(
                    f"Hành động {action} yêu cầu chạy qua Processing Worker với target_pages đã duyệt (không chạy giả thành công)."
                )

            if action == "REEXTRACT_TEXT_ONLY":
                raise SystemExit(
                    f"Hành động {action} yêu cầu chạy qua Processing Worker có phê duyệt tải MinIO (không chạy giả thành công)."
                )

            if action == "REEMBED_FROM_SECTIONS" and not args.include_reembed:
                skipped += 1
                details.append({"document_id": did, "action": action, "status": "SKIPPED", "reason": "MISSING_INCLUDE_REEMBED"})
                continue

            secs = pg_conn.execute(
                """
                SELECT id::text AS id, COALESCE(stable_section_id, id::text) AS stable_section_id,
                       location, heading, content, COALESCE(source_kind, 'EXTRACTED_TEXT') AS source_kind,
                       page_number, sheet_name, row_start, row_end, content_hash
                FROM documents.document_sections WHERE document_id::text = %s ORDER BY section_order ASC
                """,
                (did,),
            ).fetchall()

            input_hash = _canonical_sha256({"doc": dict(doc), "sections": [s["content_hash"] or _short_hash(s["content"]) for s in secs], "action": action})
            attempts = (cp["attempts"] if cp else 0) + 1
            if attempts > args.max_attempts:
                skipped += 1
                continue

            # Persist full lossless BEFORE snapshot checkpoint BEFORE external writes!
            full_prev_state = {
                "doc": {k: str(v) if hasattr(v, "isoformat") else v for k, v in dict(doc).items()},
                "sections": [dict(s) for s in secs],
                "points": [],
                "created_relation_ids": [],
                "created_structure_node_ids": [],
            }
            doc_spent = {"docs": 1, "ocr_pages": 0, "embed_chunks": 0, "model_calls": 0, "point_writes": 0}
            if cp:
                for key, value in cp["evidence"]["spent"].items():
                    doc_spent[key] += value
            pg_conn.execute(
                """
                INSERT INTO documents.upgrade_checkpoints (
                    run_id, document_id, action, status, attempts,
                    prev_version, new_version, prev_index_version, new_index_version,
                    previous_state, plan_checksum, manifest_checksum, input_hash,
                    task_type, actor, reason, error_message, updated_at
                )
                VALUES (%s, %s, %s, 'RUNNING', %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, NULL, NOW())
                ON CONFLICT (run_id, document_id) DO UPDATE SET
                    status='RUNNING', attempts=EXCLUDED.attempts,
                    previous_state=EXCLUDED.previous_state, input_hash=EXCLUDED.input_hash, updated_at=NOW()
                """,
                (
                    run_id, did, action, attempts,
                    int(doc["version_number"]), int(doc["version_number"]),
                    int(doc["active_index_version"]), int(doc["active_index_version"]),
                    json.dumps(full_prev_state, ensure_ascii=False, default=str),
                    plan.get("plan_checksum"), plan.get("manifest_checksum"), input_hash,
                    ",".join(sub_actions), args.actor or "operator", "; ".join(it.get("reasons") or []),
                ),
            )
            pg_conn.commit()

            processed += 1
            spent["docs"] += 1
            after_state: dict[str, Any] = {"sub_actions_executed": []}
            try:
                # Committing the checkpoint released the first row lock. Take
                # it again for the database-only batch, never across model calls.
                if set(sub_actions) <= PILOT_ACTIONS:
                    current = pg_conn.execute(
                        "SELECT document_code, issued_date, effective_from, effective_to FROM documents.documents WHERE id::text = %s FOR SHARE",
                        (did,),
                    ).fetchone()
                    if not current or not _metadata_matches(it, current):
                        raise RuntimeError(f"Metadata doc={did} đã thay đổi sau checkpoint.")
                for sub_act in sub_actions:
                    if sub_act == "PAYLOAD_ONLY":
                        recs = _scroll_all_doc_points(qclient, args.qdrant_collection, did, with_vectors=False)
                        if spent["point_writes"] + len(recs) > budget["point_writes"]:
                            raise RuntimeError(
                                f"Vượt ngân sách --max-point-writes ({spent['point_writes']}+{len(recs)} > {budget['point_writes']})."
                            )
                        prev_pts = []
                        for r in recs:
                            pl = dict(r.payload or {})
                            prev_pts.append({"id": str(r.id), "payload": pl})
                            matched_kind = pl.get("source_kind")
                            matched_sec_id = pl.get("section_id")
                            if not matched_kind or not matched_sec_id:
                                p_norm = _normalize_text(str(pl.get("content") or "")).lower()
                                for s in secs:
                                    s_norm = _normalize_text(str(s.get("content") or "")).lower()
                                    if s_norm and p_norm and (s_norm in p_norm or p_norm in s_norm):
                                        matched_kind = s.get("source_kind") or "EXTRACTED_TEXT"
                                        matched_sec_id = s.get("stable_section_id") or s.get("id")
                                        break
                            patch = {
                                "access_scope": doc["access_scope"],
                                "workflow_status": doc["workflow_status"] or "PUBLISHED",
                                "review_status": doc["review_status"] or "LEGACY_UNVERIFIED",
                                "document_version": int(doc["version_number"]),
                                "index_version": int(doc["active_index_version"]),
                                "is_active_version": pl.get("is_active_version") is not False,
                                "document_code": doc.get("document_code"),
                                "issued_date": str(doc["issued_date"]) if doc.get("issued_date") else None,
                                "effective_from": str(doc["effective_from"]) if doc.get("effective_from") else None,
                                "effective_to": str(doc["effective_to"]) if doc.get("effective_to") else None,
                                "validity_mode": doc.get("validity_mode") or "UNKNOWN",
                            }
                            if matched_kind:
                                patch["source_kind"] = matched_kind
                            if matched_sec_id:
                                patch["section_id"] = matched_sec_id
                                patch["stable_section_id"] = matched_sec_id
                            qclient.set_payload(
                                collection_name=args.qdrant_collection,
                                payload=patch,
                                points=[r.id],
                                wait=True,
                            )
                            spent["point_writes"] += 1
                            doc_spent["point_writes"] += 1
                        full_prev_state["points"] = prev_pts
                        after_state["updated_points"] = len(prev_pts)
                        after_state["sub_actions_executed"].append("PAYLOAD_ONLY")

                    elif sub_act == "STRUCTURE_ONLY":
                        has_tbl = pg_conn.execute(
                            "SELECT 1 FROM information_schema.tables WHERE table_schema='documents' AND table_name='document_structure_nodes'"
                        ).fetchone()
                        if not has_tbl:
                            raise RuntimeError("Cần áp dụng migration 005 trước khi chạy STRUCTURE_ONLY/RELATIONS_ONLY.")
                        from app.services.structure_analyzer import build_logical_structure_nodes

                        existing_node_ids = {
                            nr["stable_node_id"]
                            for nr in pg_conn.execute(
                                "SELECT stable_node_id FROM documents.document_structure_nodes WHERE document_id::text = %s AND version_number = %s",
                                (did, int(doc["version_number"])),
                            ).fetchall()
                        }
                        nodes = build_logical_structure_nodes(did, int(doc["version_number"]), [dict(s) for s in secs])
                        created_node_ids: list[str] = []
                        for idx, n in enumerate(nodes, start=1):
                            if n["stable_node_id"] in existing_node_ids:
                                continue
                            cur = pg_conn.execute(
                                """
                                INSERT INTO documents.document_structure_nodes (
                                    document_id, version_number, stable_node_id, parent_stable_node_id,
                                    node_type, ordinal_label, clause_path, norm_clause_key,
                                    raw_heading, display_label, stable_section_id,
                                    char_start, char_end, page_start, page_end,
                                    node_order, source_method, confidence
                                )
                                VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                                RETURNING id::text AS id
                                """,
                                (
                                    did, int(doc["version_number"]), n["stable_node_id"], n.get("parent_stable_node_id"),
                                    n["node_type"], n.get("ordinal_label"), n["clause_path"], n["norm_clause_key"],
                                    n.get("raw_heading"), n["display_label"], n.get("stable_section_id"),
                                    n.get("char_start"), n.get("char_end"), n.get("page_start"), n.get("page_end"),
                                    idx, n.get("source_method", "rule"), float(n.get("confidence", 0.9)),
                                ),
                            )
                            ins_row = cur.fetchone()
                            if ins_row:
                                created_node_ids.append(ins_row["id"])
                        full_prev_state["created_structure_node_ids"].extend(created_node_ids)
                        after_state["structure_nodes_created"] = len(created_node_ids)
                        after_state["sub_actions_executed"].append("STRUCTURE_ONLY")

                    elif sub_act == "RELATIONS_ONLY":
                        has_tbl = pg_conn.execute(
                            "SELECT 1 FROM information_schema.tables WHERE table_schema='documents' AND table_name='document_relations'"
                        ).fetchone()
                        if not has_tbl:
                            raise RuntimeError("Cần áp dụng migration 005 trước khi chạy STRUCTURE_ONLY/RELATIONS_ONLY.")
                        from app.services.relation_extractor import extract_relations_from_sections

                        existing_edges = pg_conn.execute(
                            """
                            SELECT source_document_id::text AS source_document_id,
                                   target_document_id::text AS target_document_id,
                                   relation_type, approval_status
                            FROM documents.document_relations
                            WHERE source_document_id::text = %s OR target_document_id::text = %s
                            """,
                            (did, did),
                        ).fetchall()
                        extracted_rels = extract_relations_from_sections(
                            [dict(s) for s in secs],
                            own_doc_code=doc.get("document_code"),
                            own_effective_from=str(doc["effective_from"]) if doc.get("effective_from") else None,
                        )
                        created_rel_ids: list[str] = []
                        for r in extracted_rels:
                            rel_for_res = {**r, "source_document_id": did}
                            resolved = resolve_rel_target(
                                rel_for_res,
                                [dict(h) for h in all_headers],
                                existing_edges=[dict(e) for e in existing_edges],
                            )
                            cur = pg_conn.execute(
                                """
                                INSERT INTO documents.document_relations (
                                    source_document_id, source_version_number, source_stable_section_id,
                                    source_page, source_char_start, source_char_end,
                                    evidence_excerpt, evidence_hash,
                                    target_document_id, target_raw_code, target_norm_code, target_issued_date,
                                    target_clause_path, target_norm_clause_key, target_scope,
                                    candidate_target_ids,
                                    relation_type, replacement_text, replaced_phrase,
                                    condition_note, audience_scope, effective_from,
                                    resolution_status, approval_status, confidence,
                                    extraction_method, rule_version, run_id
                                )
                                VALUES (
                                    %s::uuid, %s, %s, %s, %s, %s, %s, %s,
                                    %s::uuid, %s, %s, %s, %s, %s, %s, %s::jsonb,
                                    %s, %s, %s, %s, %s, %s, %s, 'PROPOSED', %s, %s, %s, %s
                                )
                                ON CONFLICT DO NOTHING
                                RETURNING id::text AS id
                                """,
                                (
                                    did, int(doc["version_number"]), r.get("source_stable_section_id"),
                                    r.get("source_page"), r.get("source_char_start"), r.get("source_char_end"),
                                    r["evidence_excerpt"], r["evidence_hash"],
                                    resolved.get("target_document_id"), r.get("target_raw_code"),
                                    resolved.get("target_norm_code") or r.get("target_norm_code"),
                                    r.get("target_issued_date"),
                                    r.get("target_clause_path"), r.get("target_norm_clause_key"), r.get("target_scope") or "DOCUMENT",
                                    json.dumps(resolved.get("candidate_target_ids") or [], ensure_ascii=False),
                                    r["relation_type"], r.get("replacement_text"), r.get("replaced_phrase"),
                                    r.get("condition_note"), r.get("audience_scope"), r.get("effective_from"),
                                    resolved.get("resolution_status") or "UNRESOLVED",
                                    float(r.get("confidence", 0.8)), r.get("extraction_method", "rule"), r.get("rule_version", "v1"),
                                    run_id,
                                ),
                            )
                            ins_row = cur.fetchone()
                            if ins_row:
                                created_rel_ids.append(ins_row["id"])
                        full_prev_state["created_relation_ids"].extend(created_rel_ids)
                        after_state["relations_inserted"] = len(created_rel_ids)
                        after_state["candidates_scanned"] = len(extracted_rels)
                        after_state["sub_actions_executed"].append("RELATIONS_ONLY")

                    elif sub_act == "REEMBED_FROM_SECTIONS":
                        # Staged 4-step recoverable re-embed reusing compatible vectors & keeping old version intact!
                        from app.services.chunker import build_chunks_from_sections
                        from qdrant_client import models as qmodels
                        import httpx

                        chunks = build_chunks_from_sections([dict(s) for s in secs], document_version=int(doc["version_number"]))
                        if not chunks:
                            raise RuntimeError("Không tạo được chunk từ sections đã lưu.")
                        old_recs = _scroll_all_doc_points(qclient, args.qdrant_collection, did, with_vectors=True)
                        reusable: dict[str, list[float]] = {}
                        for r in old_recs:
                            pl = dict(r.payload or {})
                            vec = list(r.vector) if isinstance(r.vector, (list, tuple)) else None
                            if (
                                vec
                                and pl.get("source_kind") not in {"AI_SUMMARY", "METADATA"}
                                and pl.get("chunk_hash")
                                and pl.get("embedding_provider") == args.expected_embedding_provider
                                and pl.get("embedding_model") == args.expected_embedding_model
                                and (args.expected_embedding_dim is None or len(vec) == args.expected_embedding_dim)
                            ):
                                reusable[pl["chunk_hash"]] = vec

                        missing_idx = [i for i, ch in enumerate(chunks) if ch["chunk_hash"] not in reusable]
                        if spent["embed_chunks"] + len(missing_idx) > budget["embed_chunks"]:
                            raise RuntimeError(
                                f"Vượt ngân sách --max-embed-chunks ({spent['embed_chunks']}+{len(missing_idx)} > {budget['embed_chunks']})."
                            )
                        if missing_idx and spent["model_calls"] + 1 > budget["model_calls"]:
                            raise RuntimeError(
                                f"Vượt ngân sách --max-model-calls ({spent['model_calls']}+1 > {budget['model_calls']})."
                            )
                        if spent["point_writes"] + len(chunks) > budget["point_writes"]:
                            raise RuntimeError(
                                f"Vượt ngân sách --max-point-writes ({spent['point_writes']}+{len(chunks)} > {budget['point_writes']})."
                            )
                        if missing_idx and not args.embedding_endpoint:
                            raise RuntimeError("Cần --embedding-endpoint để tính vector cho các đoạn mới.")

                        vectors_map: dict[int, list[float]] = {
                            i: reusable[ch["chunk_hash"]] for i, ch in enumerate(chunks) if ch["chunk_hash"] in reusable
                        }
                        if missing_idx:
                            resp = httpx.post(
                                args.embedding_endpoint,
                                headers={"X-Internal-Token": args.internal_token} if args.internal_token else {},
                                json={"texts": [chunks[i]["content"] for i in missing_idx], "input_type": "document"},
                                timeout=180.0,
                            )
                            resp.raise_for_status()
                            new_vecs = resp.json()["embeddings"]
                            for i, vec in zip(missing_idx, new_vecs):
                                vectors_map[i] = vec
                            spent["embed_chunks"] += len(missing_idx)
                            doc_spent["embed_chunks"] += len(missing_idx)
                            spent["model_calls"] += 1
                            doc_spent["model_calls"] += 1

                        prev_idx_ver = int(doc["active_index_version"])
                        new_idx_ver = prev_idx_ver + 1
                        pts = [
                            qmodels.PointStruct(
                                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"knowdesk:{did}:v{new_idx_ver}:{ch['chunk_id']}")),
                                vector=vectors_map[i],
                                payload={
                                    "document_id": did,
                                    "doc_title": doc["title"],
                                    "category": doc.get("document_type") or doc.get("category") or "Khác",
                                    "access_scope": doc["access_scope"],
                                    "document_version": int(doc["version_number"]),
                                    "index_version": new_idx_ver,
                                    "is_active_version": False,  # Step 1: Stage hidden FIRST!
                                    "workflow_status": doc["workflow_status"],
                                    "review_status": doc["review_status"],
                                    "document_code": doc.get("document_code"),
                                    "issued_date": str(doc["issued_date"]) if doc.get("issued_date") else None,
                                    "effective_from": str(doc["effective_from"]) if doc.get("effective_from") else None,
                                    "effective_to": str(doc["effective_to"]) if doc.get("effective_to") else None,
                                    "validity_mode": doc.get("validity_mode") or "UNKNOWN",
                                    "chunk_id": ch["chunk_id"],
                                    "chunk_hash": ch["chunk_hash"],
                                    "section_id": ch.get("stable_section_id") or ch.get("section_id"),
                                    "stable_section_id": ch.get("stable_section_id") or ch.get("section_id"),
                                    "source_kind": ch["source_kind"],
                                    "chunk_index": ch["chunk_index"],
                                    "location": ch["location"],
                                    "heading": ch["heading"],
                                    "content": ch["content"],
                                    "embedding_provider": args.expected_embedding_provider,
                                    "embedding_model": args.expected_embedding_model,
                                },
                            )
                            for i, ch in enumerate(chunks)
                        ]
                        qclient.upsert(collection_name=args.qdrant_collection, points=pts, wait=True)
                        spent["point_writes"] += len(pts)
                        doc_spent["point_writes"] += len(pts)

                        if getattr(args, "simulate_crash_after_stage", False):
                            raise RuntimeError("SIMULATED_CRASH_AFTER_STAGE")

                        # Step 2: Fence pending_index_version in DB (checks concurrent version/revoke!)
                        fence = pg_conn.execute(
                            """
                            UPDATE documents.documents
                            SET pending_index_version = %s, updated_at = NOW()
                            WHERE id::text = %s AND COALESCE(version_number, 1) = %s AND COALESCE(workflow_status, 'PUBLISHED') <> 'REVOKED'
                            RETURNING id::text AS id
                            """,
                            (new_idx_ver, did, int(doc["version_number"])),
                        ).fetchone()
                        pg_conn.commit()
                        if not fence:
                            raise RuntimeError("CONCURRENT_VERSION_CHANGE_OR_REVOKED_BEFORE_CUTOVER")

                        # Step 3: Activate Qdrant v_new (keeping v_old deactivated, NOT deleted!)
                        old_ids = [r.id for r in old_recs]
                        new_ids = [p.id for p in pts]
                        try:
                            qclient.set_payload(collection_name=args.qdrant_collection, payload={"is_active_version": True}, points=new_ids, wait=True)
                            if old_ids:
                                qclient.set_payload(collection_name=args.qdrant_collection, payload={"is_active_version": False}, points=old_ids, wait=True)
                            if getattr(args, "simulate_crash_after_activate", False):
                                raise RuntimeError("SIMULATED_CRASH_AFTER_ACTIVATE")
                            # Step 4: Commit DB active_index_version and clear pending_index_version
                            pg_conn.execute(
                                "UPDATE documents.documents SET active_index_version = %s, pending_index_version = NULL, embedding_provider = %s, embedding_model = %s, updated_at = NOW() WHERE id::text = %s",
                                (new_idx_ver, args.expected_embedding_provider, args.expected_embedding_model, did),
                            )
                        except Exception:
                            # Compensating rollback back to prev_idx_ver!
                            if old_ids:
                                qclient.set_payload(collection_name=args.qdrant_collection, payload={"is_active_version": True}, points=old_ids, wait=True)
                            qclient.set_payload(collection_name=args.qdrant_collection, payload={"is_active_version": False}, points=new_ids, wait=True)
                            pg_conn.execute(
                                "UPDATE documents.documents SET pending_index_version = NULL, active_index_version = %s, updated_at = NOW() WHERE id::text = %s",
                                (prev_idx_ver, did),
                            )
                            pg_conn.commit()
                            raise

                        full_prev_state["points"] = [{"id": str(r.id), "payload": dict(r.payload or {})} for r in old_recs]
                        after_state.update({
                            "new_index_version": new_idx_ver,
                            "embedded_new": len(missing_idx),
                            "reused": len(chunks) - len(missing_idx),
                        })
                        after_state["sub_actions_executed"].append("REEMBED_FROM_SECTIONS")
                        pg_conn.execute(
                            "UPDATE documents.upgrade_checkpoints SET new_index_version = %s WHERE run_id = %s AND document_id = %s",
                            (new_idx_ver, run_id, did),
                        )

                pg_conn.execute(
                    """
                    UPDATE documents.upgrade_checkpoints
                    SET status = 'SUCCEEDED', previous_state = %s::jsonb, after_state = %s::jsonb,
                        evidence = %s::jsonb, error_message = NULL, updated_at = NOW()
                    WHERE run_id = %s AND document_id = %s
                    """,
                    (
                        json.dumps(full_prev_state, ensure_ascii=False, default=str),
                        json.dumps(after_state, ensure_ascii=False, default=str),
                        json.dumps({"spent": doc_spent}, ensure_ascii=False),
                        run_id, did,
                    ),
                )
                pg_conn.commit()
                succeeded += 1
                details.append({"document_id": did, "action": action, "status": "SUCCEEDED", **after_state})
            except Exception as exc:
                pg_conn.rollback()
                failed += 1
                pg_conn.execute(
                    "UPDATE documents.upgrade_checkpoints SET status = 'FAILED', evidence = %s::jsonb, error_message = %s, updated_at = NOW() WHERE run_id = %s AND document_id = %s",
                    (json.dumps({"spent": doc_spent}, ensure_ascii=False), str(exc)[:400], run_id, did),
                )
                pg_conn.commit()
                details.append({"document_id": did, "action": action, "status": "FAILED", "error": str(exc)[:200]})
                if failed >= args.max_errors:
                    break
    finally:
        pg_conn.close()

    return {
        "run_id": run_id,
        "budget": budget,
        "spent": spent,
        "processed": processed,
        "succeeded": succeeded,
        "failed": failed,
        "skipped": skipped,
        "details": details,
    }


# A derived-data pilot may add nodes/relations, never change these source fields.
PROTECTED_FIELDS = (
    "content_hash", "section_hashes", "access_scope", "status", "workflow_status", "review_status",
    "minio_exists", "minio_bucket", "minio_object_key", "minio_etag", "file_size_bytes",
    "manual_locked_fields", "sections_manually_edited", "version_number", "active_index_version",
    "pending_index_version", "qdrant_point_count", "qdrant_points_by_version", "active_point_ids",
    "staged_point_ids", "active_serving_versions", "point_digests",
)
PILOT_ACTIONS = {"STRUCTURE_ONLY", "RELATIONS_ONLY"}


def _queue_issues(info: dict[str, Any]) -> list[str]:
    if info.get("status") != "ok":
        return ["RabbitMQ chưa xác minh được hàng đợi."]
    issues = []
    for key in ("messages_ready", "messages_unacknowledged"):
        n = info.get(key)
        if type(n) is not int or n < 0:
            issues.append(f"RabbitMQ không rõ {key}.")
        elif n:
            issues.append(f"RabbitMQ {key}={n}, kho chưa đứng yên.")
    return issues


def _manifest_checksum(report: dict[str, Any]) -> str:
    return _canonical_sha256({key: report.get(key) for key in ("target", "protected_ids", "totals", "items")})


def _plan_checksum(report: dict[str, Any]) -> str:
    return _canonical_sha256({key: value for key, value in report.items() if key != "plan_checksum"})


def _index_report(report: dict[str, Any], label: str, issues: list[str]) -> dict[str, dict]:
    def error(message: str) -> None:
        issues.append(f"{label}: {message}")

    ids = report.get("protected_ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i.strip() for i in ids):
        error("protected_ids thiếu hoặc không hợp lệ.")
        ids = []
    if len(set(ids)) != len(ids):
        error("protected_ids có ID trùng.")
    items = report.get("items")
    if not isinstance(items, list) or not items:
        error("thiếu items.")
        items = []
    if report.get("unverified_components") != []:
        error(f"thành phần chưa xác minh: {report.get('unverified_components')}.")
    target = report.get("target") or {}
    if not target or not target.get("postgres_db") or not target.get("qdrant_collection"):
        error("thiếu DB hoặc collection đích.")
    else:
        if target.get("minio_verified_ok_count") != len(ids):
            error("MinIO chưa xác nhận đủ số file.")
        for component in ("minio", "qdrant"):
            if target.get(f"{component}_status") != "ok":
                error(f"{component} chưa xác minh.")
        for issue in _queue_issues(target.get("rabbitmq_status") or {}):
            error(issue)
    if report.get("config_version") == CONFIG_VERSION and not report.get("manifest_checksum"):
        error("thiếu manifest_checksum.")
    elif report.get("manifest_checksum") and report["manifest_checksum"] != _manifest_checksum(report):
        error("manifest_checksum không khớp.")
    totals = report.get("totals") or {}
    if totals.get("documents") != len(ids) or totals.get("expected_documents") not in (None, len(ids)):
        error("tổng documents không khớp tập ID.")
    for key in ("orphan_qdrant_points", "orphan_qdrant_doc_ids", "missing_document_id_points"):
        if totals.get(key) != 0:
            error(f"{key}={totals.get(key)} (yêu cầu 0).")

    by_id = {}
    all_points = set()
    total_points = 0
    for item in items:
        did = item.get("document_id") if isinstance(item, dict) else None
        if not isinstance(did, str) or not did.strip():
            error("item thiếu document_id.")
            continue
        if did in by_id:
            error(f"doc={did}: item trùng ID.")
        by_id[did] = item
        missing = [k for k in PROTECTED_FIELDS if k not in item]
        missing_meta = [f"{k}_hash" for k in SOURCE_METADATA_FIELDS if not item.get(f"{k}_hash")]
        if missing or missing_meta:
            if missing:
                error(f"doc={did}: thiếu trường {missing}.")
            if missing_meta:
                error(
                    f"doc={did}: thiếu bằng chứng metadata {missing_meta} — "
                    "cần lập lại baseline và kế hoạch mới trong lượt triển khai được duyệt riêng."
                )
            continue
        if (item["minio_exists"] is not True or not item["minio_bucket"]
                or not item["minio_object_key"] or not item["minio_etag"]
                or type(item["file_size_bytes"]) is not int):
            error(f"doc={did}: thiếu thông tin file MinIO.")
        hashes = item["section_hashes"]
        if (not item["access_scope"] or not item["content_hash"] or not isinstance(hashes, list)
                or item.get("section_count", len(hashes)) != len(hashes)
                or any(not isinstance(h, list) or len(h) != 3 or not all(h) for h in hashes)):
            error(f"doc={did}: thiếu quyền hoặc hash.")
        if any(type(item[k]) is not int or item[k] < 1 for k in ("version_number", "active_index_version")):
            error(f"doc={did}: phiên bản không hợp lệ.")
        if item["status"] not in {"INDEXED", "FAILED"} or item["pending_index_version"] is not None:
            error(f"doc={did}: job đang chờ hoặc đang xử lý.")
        count = item["qdrant_point_count"]
        active, staged = item["active_point_ids"], item["staged_point_ids"]
        digests = item["point_digests"]
        versions = item["qdrant_points_by_version"]
        if (type(count) is not int or count < 0 or not isinstance(digests, dict)
                or not isinstance(active, list) or not isinstance(staged, list)
                or not isinstance(versions, dict) or any(type(v) is not int or v < 0 for v in versions.values())
                or not all(isinstance(pid, str) and pid for pid in active + staged)):
            error(f"doc={did}: dữ liệu point không hợp lệ.")
            continue
        total_points += count
        points = set(active + staged)
        if (count != len(active) + len(staged) or count != len(points) or count != sum(versions.values())
                or points != set(digests) or points & all_points or not all(digests.values())):
            error(f"doc={did}: số lượng, danh sách hoặc digest point không khớp.")
        all_points.update(points)
        if ((count and not active) or item["active_serving_versions"] != ([item["active_index_version"]] if active else [])
                or len(active) > versions.get(str(item["active_index_version"]), 0)):
            error(f"doc={did}: active_serving_versions lệch active_index_version.")
    for desc, diff in (("thiếu", set(ids) - by_id.keys()), ("thừa", by_id.keys() - set(ids))):
        if diff:
            error(f"items {desc} {len(diff)} ID: {sorted(diff)[:10]}")
    if "sections" in totals and totals["sections"] != sum(len(it.get("section_hashes") or []) for it in by_id.values()):
        error("tổng số đoạn không khớp section_hashes.")
    if "sum_versions" in totals and totals["sum_versions"] != sum(
        it.get("version_number", 0) for it in by_id.values() if type(it.get("version_number")) is int
    ):
        error("tổng phiên bản không khớp version_number.")
    if totals.get("qdrant_points") != total_points:
        error(f"qdrant_points={totals.get('qdrant_points')} lệch tổng từng ID ({total_points}).")
    return by_id


def _reconcile(
    baseline: dict, current: dict, allowed: dict[str, set[str]], *, baseline_items: dict | None = None,
) -> list[str]:
    issues = []
    # Preserve ID diagnostics even when the baseline item table is incomplete.
    expected = {i for i in baseline.get("protected_ids") or [] if isinstance(i, str)}
    observed = set(current.get("protected_ids") or [])
    for desc, diff in (("Thiếu", expected - observed), ("Phát sinh", observed - expected)):
        if diff:
            issues.append(f"{desc} {len(diff)} ID so với baseline: {sorted(diff)[:10]}")
    base = baseline_items if baseline_items is not None else _index_report(baseline, "baseline", issues)
    live = _index_report(current, "inventory", issues)
    for key in ("postgres_db", "qdrant_collection", "rabbitmq_queue", "qdrant_vector_size", "schema_has_005"):
        if (baseline.get("target") or {}).get(key) != (current.get("target") or {}).get(key):
            issues.append(f"Đích {key} khác baseline.")
    for did in sorted(base.keys() & live.keys()):
        if base[did].get("primary_action") in PILOT_ACTIONS and allowed.get(did):
            issues.append(f"doc={did}: không cho phép ngoại lệ khi chỉ bổ sung cấu trúc hoặc quan hệ.")
        changed = [
            k for k in (*PROTECTED_FIELDS, "file_ext", "embedding_fingerprint")
            if k not in allowed.get(did, ()) and base[did].get(k) != live[did].get(k)
        ]
        # Source identity and validity are never allowed changes, even on resume.
        changed.extend(
            k for k in SOURCE_METADATA_FIELDS if base[did].get(f"{k}_hash") != live[did].get(f"{k}_hash")
        )
        if changed:
            issues.append(f"doc={did}: thay đổi ngoài kế hoạch {changed}.")
    return issues


def verify_against_baseline(args: argparse.Namespace) -> dict[str, Any]:
    """Verify is a reconciliation, not a stand-alone inventory."""
    report = {}
    issues = []
    stage = "đọc --baseline-manifest"
    try:
        if not getattr(args, "baseline_manifest", None):
            stage = "đối soát vì thiếu --baseline-manifest"
            raise ValueError("--baseline-manifest")
        baseline = json.loads(Path(args.baseline_manifest).read_text(encoding="utf-8"))
        allowed = {}
        if getattr(args, "allowed_changes_file", None):
            stage = "đọc --allowed-changes-file"
            changes = json.loads(Path(args.allowed_changes_file).read_text(encoding="utf-8"))
            for did, fields in changes.items():
                if not isinstance(fields, list) or set(fields) - set(PROTECTED_FIELDS) - {"file_ext", "embedding_fingerprint"}:
                    raise ValueError("allowed-changes-file không hợp lệ")
                allowed[did] = set(fields)
        stage = "kiểm kê lại kho"
        report = collect_inventory(args)
        stage = "đối soát baseline và inventory"
        issues.extend(_reconcile(baseline, report, allowed))
    except Exception as exc:
        # Do not include the connection string or raw client errors in CLI output.
        issues.append(f"Không thể {stage} ({type(exc).__name__}).")
    totals = report.get("totals") or {}
    return {
        "ok": not issues,
        "issues": issues,
        "documents": totals.get("documents"),
        "distinct_protected_ids": len(set(report.get("protected_ids") or [])),
        "qdrant_points": totals.get("qdrant_points"),
        "multi_active_serving_docs": sum(len(it.get("active_serving_versions") or []) > 1 for it in report.get("items") or []),
        "action_counts": report.get("action_counts", {}),
        "unverified_components": report.get("unverified_components", []),
    }


def rollback_run(args: argparse.Namespace) -> dict[str, Any]:
    """Rollback a checkpointed run cleanly without restoring revoked documents or widened permissions."""
    if not (args.apply and args.run_id and args.confirm_env):
        raise SystemExit("Cần đủ --apply, --run-id <id> và --confirm-env <expected_db_name> để rollback.")
    target_db = _target_db(args.postgres_dsn)
    if not target_db or args.confirm_env != target_db:
        raise SystemExit("Từ chối rollback: --confirm-env khác DB đích.")

    live = collect_inventory(args)
    reasons = list(live.get("apply_block_reasons") or [])
    _index_report(live, "inventory", reasons)
    if live.get("apply_allowed") is not True or reasons:
        reasons = reasons or ["không xác minh được kho"]
        raise SystemExit(f"Từ chối rollback: {'; '.join(reasons)}")
    filter_ids = {x.strip() for x in (args.doc_ids or "").split(",") if x.strip()}
    pg_conn = _connect_pg_rw(args.postgres_dsn)
    qclient = _connect_qdrant(args.qdrant_host, args.qdrant_port)
    reverted = 0
    preserved_security = 0
    try:
        rows = pg_conn.execute(
            """
            SELECT document_id, action, prev_version, prev_index_version, new_index_version, previous_state
            FROM documents.upgrade_checkpoints
            WHERE run_id = %s AND status = 'SUCCEEDED'
            """,
            (args.run_id,),
        ).fetchall()
        for r in rows:
            did = r["document_id"]
            if filter_ids and did not in filter_ids:
                continue
            cur = pg_conn.execute(
                "SELECT access_scope, COALESCE(workflow_status, 'PUBLISHED') AS workflow_status FROM documents.documents WHERE id::text = %s",
                (did,),
            ).fetchone()
            if not cur:
                continue
            prev_state = r["previous_state"] or {}
            action = r["action"]

            if action == "PAYLOAD_ONLY":
                for pt in prev_state.get("points") or []:
                    old_pl = dict(pt.get("payload") or {})
                    if cur["workflow_status"] == "REVOKED":
                        old_pl["workflow_status"] = "REVOKED"
                        preserved_security += 1
                    old_pl["access_scope"] = cur["access_scope"]
                    qclient.set_payload(
                        collection_name=args.qdrant_collection,
                        payload=old_pl,
                        points=[pt["id"]],
                        wait=True,
                    )
            elif action == "METADATA_REVIEW_ONLY":
                old_rev = (prev_state.get("doc") or {}).get("review_status") or prev_state.get("review_status")
                if old_rev:
                    pg_conn.execute(
                        "UPDATE documents.documents SET review_status = %s, updated_at = NOW() WHERE id::text = %s",
                        (old_rev, did),
                    )
            elif action == "STRUCTURE_ONLY":
                node_ids = prev_state.get("created_structure_node_ids") or []
                if node_ids:
                    pg_conn.execute(
                        "DELETE FROM documents.document_structure_nodes WHERE document_id::text = %s AND id::text = ANY(%s)",
                        (did, node_ids),
                    )
            elif action == "RELATIONS_ONLY":
                # Surgical rollback: delete ONLY relations created by this run that were NOT approved or edited later!
                rel_ids = prev_state.get("created_relation_ids") or []
                if rel_ids:
                    pg_conn.execute(
                        """
                        DELETE FROM documents.document_relations
                        WHERE run_id = %s
                          AND source_document_id::text = %s
                          AND id::text = ANY(%s)
                          AND approval_status = 'PROPOSED'
                          AND updated_at = created_at
                        """,
                        (args.run_id, did, rel_ids),
                    )
                node_ids = prev_state.get("created_structure_node_ids") or []
                if node_ids:
                    pg_conn.execute(
                        "DELETE FROM documents.document_structure_nodes WHERE document_id::text = %s AND id::text = ANY(%s)",
                        (did, node_ids),
                    )
            elif action == "REEMBED_FROM_SECTIONS":
                prev_iv = int(r.get("prev_index_version") or 1)
                recs = _scroll_all_doc_points(qclient, args.qdrant_collection, did, with_vectors=False)
                restore_ids = [
                    rec.id for rec in recs
                    if int((rec.payload or {}).get("index_version") or 1) == prev_iv
                ]
                deactivate_ids = [rec.id for rec in recs if rec.id not in set(restore_ids)]
                if restore_ids:
                    qclient.set_payload(collection_name=args.qdrant_collection, payload={"is_active_version": True}, points=restore_ids, wait=True)
                if deactivate_ids:
                    qclient.set_payload(collection_name=args.qdrant_collection, payload={"is_active_version": False}, points=deactivate_ids, wait=True)
                if cur["workflow_status"] == "REVOKED" and restore_ids:
                    qclient.set_payload(collection_name=args.qdrant_collection, payload={"workflow_status": "REVOKED"}, points=restore_ids, wait=True)
                    preserved_security += 1
                if restore_ids:
                    qclient.set_payload(collection_name=args.qdrant_collection, payload={"access_scope": cur["access_scope"]}, points=restore_ids, wait=True)
                pg_conn.execute(
                    "UPDATE documents.documents SET active_index_version = %s, pending_index_version = NULL, updated_at = NOW() WHERE id::text = %s",
                    (prev_iv, did),
                )

            pg_conn.execute(
                "UPDATE documents.upgrade_checkpoints SET status = 'ROLLED_BACK', updated_at = NOW() WHERE run_id = %s AND document_id = %s",
                (args.run_id, did),
            )
            pg_conn.commit()
            reverted += 1
    finally:
        pg_conn.close()
    return {"run_id": args.run_id, "reverted": reverted, "security_preserved_revoked": preserved_security}


def _add_conn_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--postgres-dsn", default=os.getenv("UPGRADE_POSTGRES_DSN", "postgresql://knowdesk:knowdesk_password@localhost:5432/knowdesk_ai"))
    parser.add_argument("--qdrant-host", default=os.getenv("QDRANT_HOST", "localhost"))
    parser.add_argument("--qdrant-port", type=int, default=int(os.getenv("QDRANT_PORT", "6333")))
    parser.add_argument("--qdrant-collection", default=os.getenv("QDRANT_COLLECTION", "knowdesk_documents"))
    parser.add_argument("--minio-endpoint", default=None)
    parser.add_argument("--minio-user", default=os.getenv("MINIO_ROOT_USER"))
    parser.add_argument("--minio-password", default=os.getenv("MINIO_ROOT_PASSWORD"))
    parser.add_argument("--minio-secure", action="store_true")
    parser.add_argument("--rabbitmq-mgmt-url", default=None)
    parser.add_argument("--rabbitmq-user", default=os.getenv("RABBITMQ_DEFAULT_USER", "knowdesk"))
    parser.add_argument("--rabbitmq-pass", default=os.getenv("RABBITMQ_DEFAULT_PASS", "knowdesk_password"))
    parser.add_argument("--rabbitmq-queue", default=os.getenv("RABBITMQ_QUEUE_DOCUMENT_PROCESSING", "document.processing"))
    parser.add_argument("--expected-embedding-provider", default=None)
    parser.add_argument("--expected-embedding-model", default=None)
    parser.add_argument("--expected-embedding-dim", type=int, default=None)
    parser.add_argument("--expected-doc-count", type=int, default=None)
    parser.add_argument("--scan-relations", action="store_true")
    parser.add_argument("--scan-structure", action="store_true")
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="KnowDesk AI — Công cụ kiểm kê & nâng cấp kho tài liệu an toàn (v3)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_inv = sub.add_parser("inventory", help="Kiểm kê chỉ đọc (--dry-run mặc định)")
    _add_conn_args(p_inv)
    p_inv.add_argument("--dry-run", action="store_true", default=True)

    p_plan = sub.add_parser("plan", help="Lập kế hoạch nâng cấp ít tốn nhất (--dry-run mặc định)")
    _add_conn_args(p_plan)
    p_plan.add_argument("--dry-run", action="store_true", default=True)

    p_apply = sub.add_parser("apply", help="Áp dụng kế hoạch đã duyệt (bắt buộc đủ cờ, backup manifest, allowlist & ngân sách)")
    _add_conn_args(p_apply)
    p_apply.add_argument("--apply", action="store_true")
    p_apply.add_argument("--plan-file", required=True)
    p_apply.add_argument("--backup-manifest", required=True)
    p_apply.add_argument("--confirm-env", required=True)
    p_apply.add_argument("--run-id", default=None)
    p_apply.add_argument("--doc-ids", default="")
    p_apply.add_argument("--allow-ids-file", default=None)
    p_apply.add_argument("--pilot", action="store_true", help="Tối đa 5 ID, chỉ cấu trúc/quan hệ và ngân sách ngoài DB bằng 0")
    p_apply.add_argument("--max-docs", type=int, default=5)
    p_apply.add_argument("--max-ocr-pages", type=int, default=0)
    p_apply.add_argument("--max-embed-chunks", type=int, default=0)
    p_apply.add_argument("--max-model-calls", type=int, default=0)
    p_apply.add_argument("--max-point-writes", type=int, default=0)
    p_apply.add_argument("--allow-minio-download", action="store_true")
    p_apply.add_argument("--embedding-endpoint", default=None)
    p_apply.add_argument("--internal-token", default=os.getenv("INTERNAL_SERVICE_TOKEN", ""))
    p_apply.add_argument("--actor", default="operator")
    p_apply.add_argument("--resume", action="store_true")
    p_apply.add_argument("--retry-failed-only", action="store_true")
    p_apply.add_argument("--include-reembed", action="store_true")
    p_apply.add_argument("--max-attempts", type=int, default=3)
    p_apply.add_argument("--max-errors", type=int, default=2)

    p_ver = sub.add_parser("verify", help="Đối soát chỉ đọc theo tập protected_ids")
    _add_conn_args(p_ver)
    p_ver.add_argument("--baseline-manifest", default=None, help="Bắt buộc để đối soát, thiếu trả mã 2")
    p_ver.add_argument("--allowed-changes-file", default=None)

    p_rb = sub.add_parser("rollback", help="Hoàn nguyên đợt nâng cấp (không khôi phục quyền/văn bản đã thu hồi)")
    _add_conn_args(p_rb)
    p_rb.add_argument("--apply", action="store_true")
    p_rb.add_argument("--run-id", required=True)
    p_rb.add_argument("--confirm-env", required=True)
    p_rb.add_argument("--doc-ids", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command in {"inventory", "plan"}:
        report = collect_inventory(args)
        j_path, c_path, m_path = _write_report(report, args.report_dir, args.command)
        print(json.dumps({
            "command": args.command,
            "run_id": report["run_id"],
            "manifest_checksum": report["manifest_checksum"],
            "plan_checksum": report["plan_checksum"],
            "apply_allowed": report["apply_allowed"],
            "apply_block_reasons": report["apply_block_reasons"],
            "unverified_components": report["unverified_components"],
            "target": report["target"],
            "totals": report["totals"],
            "action_counts": report["action_counts"],
            "flag_counts": report["flag_counts"],
            "json_report": str(j_path),
            "csv_report": str(c_path),
            "md_report": str(m_path),
        }, ensure_ascii=False, indent=2))
        return 2 if args.command == "plan" and not report["apply_allowed"] else 0

    if args.command == "verify":
        res = verify_against_baseline(args)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 2

    if args.command == "apply":
        res = apply_plan(args)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["failed"] == 0 else 2

    if args.command == "rollback":
        res = rollback_run(args)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
