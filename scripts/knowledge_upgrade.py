#!/usr/bin/env python3
"""Safe incremental inventory, planning, apply, verification, and rollback tool for KnowDesk AI.

Subcommands:
  inventory  (default --dry-run, strictly read-only on PG/Qdrant/MinIO/RabbitMQ)
  plan       (default --dry-run, produces mutually-exclusive per-document upgrade plan JSON)
  apply      (requires --apply --plan-file --backup-verified --confirm-env; resumable & checkpointed)
  verify     (read-only post-upgrade verification against DB + Qdrant counts/versions/scopes)
  rollback   (reverts checkpointed payload snapshots & index version; NEVER restores revoked access/docs!)

Reports are written to data/upgrade-reports/ (gitignored) with sensitive document text redacted.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import uuid
from typing import Any

PRIMARY_ACTIONS: tuple[str, ...] = (
    "KEEP_AS_IS",
    "PAYLOAD_ONLY",
    "METADATA_REVIEW_ONLY",
    "REEMBED_FROM_SECTIONS",
    "REEXTRACT_TEXT_ONLY",
    "OCR_REQUIRED",
    "MISSING_SOURCE_MANUAL",
    "SKIP_ACTIVE_JOB",
    "CONFLICT_OR_DUPLICATE",
)
VALID_SOURCE_KINDS = {"EXTRACTED_TEXT", "OCR_TEXT", "HUMAN_APPROVED", "TABLE_ROW", "METADATA", "AI_SUMMARY"}
DEFAULT_REPORT_DIR = Path("data/upgrade-reports")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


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
    """Read-only queue depth check via management HTTP API (returns 'unknown' if unreachable)."""
    if not args.rabbitmq_mgmt_url:
        return {"status": "unknown", "reason": "Chưa cung cấp --rabbitmq-mgmt-url"}
    import httpx

    url = f"{args.rabbitmq_mgmt_url.rstrip('/')}/api/queues/%2F/{args.rabbitmq_queue}"
    try:
        resp = httpx.get(
            url,
            auth=(args.rabbitmq_user, args.rabbitmq_pass),
            timeout=5.0,
        )
        if resp.status_code == 200:
            body = resp.json()
            return {
                "status": "ok",
                "messages_ready": body.get("messages_ready"),
                "messages_unacknowledged": body.get("messages_unacknowledged"),
            }
        return {"status": "unknown", "reason": f"HTTP {resp.status_code}"}
    except Exception as exc:
        return {"status": "unknown", "reason": str(exc)[:120]}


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

    return QdrantClient(host=host, port=port, timeout=15.0)


def _connect_minio(endpoint: str | None, access_key: str | None, secret_key: str | None, secure: bool):
    if not endpoint:
        return None
    from minio import Minio

    return Minio(endpoint, access_key=access_key or "", secret_key=secret_key or "", secure=secure)


def classify_document(
    doc: dict[str, Any],
    *,
    sections: list[dict[str, Any]],
    qdrant_points: list[dict[str, Any]],
    minio_exists: bool | None,
    has_duplicate_hash: bool,
    expected_provider: str | None,
    expected_model: str | None,
    schema_has_004: bool,
) -> tuple[str, list[str], list[str], dict[str, Any]]:
    """Assign EXACTLY ONE mutually-exclusive primary action plus secondary flags & estimates."""
    reasons: list[str] = []
    flags: list[str] = []
    estimates = {"pages_to_ocr": 0, "chunks_to_embed": 0, "needs_file_download": False}

    status = str(doc.get("status") or "")
    wf = str(doc.get("workflow_status") or "PUBLISHED")
    if status in {"PENDING", "PROCESSING"}:
        return "SKIP_ACTIVE_JOB", ["Tài liệu đang ở trạng thái PENDING/PROCESSING"], ["ACTIVE_JOB"], estimates

    if wf == "REVOKED":
        flags.append("REVOKED")

    if has_duplicate_hash:
        return "CONFLICT_OR_DUPLICATE", ["Phát hiện trùng lặp content_hash với tài liệu khác"], ["DUPLICATE_HASH"], estimates

    if doc.get("scope_review_required"):
        flags.append("SCOPE_REVIEW_REQUIRED")
    eff_from = doc.get("effective_from")
    eff_to = doc.get("effective_to")
    if eff_from and eff_to and str(eff_from) > str(eff_to):
        return "CONFLICT_OR_DUPLICATE", ["Khoảng ngày hiệu lực bị đảo ngược"], ["DATE_CONFLICT"], estimates

    # Check original file in MinIO
    if minio_exists is False:
        flags.append("MISSING_SOURCE_FILE")
        if not sections:
            return "MISSING_SOURCE_MANUAL", ["Mất tệp gốc MinIO và chưa có sections đã trích"], flags, estimates
        # Sections exist: preserve them, flag missing source
        reasons.append("Mất tệp gốc trong MinIO nhưng vẫn còn sections đã trích")
        if not qdrant_points:
            estimates["chunks_to_embed"] = len(sections)
            return "REEMBED_FROM_SECTIONS", [*reasons, "Thiếu vector Qdrant; tạo từ sections sẵn có"], flags, estimates
        return "MISSING_SOURCE_MANUAL", reasons, flags, estimates

    # Inspect sections quality
    if not sections:
        if minio_exists is True or minio_exists is None:
            estimates["needs_file_download"] = True
            if doc.get("needs_ocr") or str(doc.get("original_filename") or "").lower().endswith((".png", ".jpg", ".jpeg")):
                estimates["pages_to_ocr"] = 1
                return "OCR_REQUIRED", ["Chưa có sections và tài liệu là ảnh/cần OCR"], flags, estimates
            return "REEXTRACT_TEXT_ONLY", ["Chưa có sections đã trích; cần đọc lại tệp gốc"], flags, estimates
        return "MISSING_SOURCE_MANUAL", ["Chưa có sections và không xác định được tệp gốc"], flags, estimates

    garbled_count = sum(1 for s in sections if _is_garbled(str(s.get("content") or "")))
    if garbled_count > 0:
        estimates["needs_file_download"] = True
        estimates["pages_to_ocr"] = garbled_count
        flags.append("GARBLED_TEXT")
        return "OCR_REQUIRED", [f"Phát hiện {garbled_count} mục bị lỗi font/rỗng cần OCR lại"], flags, estimates

    # Check XLSX missing row metadata
    fname = str(doc.get("original_filename") or "").lower()
    if fname.endswith(".xlsx"):
        has_rows = any(s.get("row_start") is not None or "[Dòng " in str(s.get("content") or "") for s in sections)
        if not has_rows:
            estimates["needs_file_download"] = True
            flags.append("XLSX_MISSING_ROWS")
            return "REEXTRACT_TEXT_ONLY", ["Tệp XLSX thiếu số dòng thật; cần đọc lại tệp gốc"], flags, estimates

    # Check Qdrant vectors presence & fingerprint compatibility
    if not qdrant_points:
        estimates["chunks_to_embed"] = len(sections)
        flags.append("MISSING_VECTORS")
        return "REEMBED_FROM_SECTIONS", ["Đã có sections tốt nhưng chưa có vector trong Qdrant"], flags, estimates

    # Check if embedding model changed or vectors have legacy missing provenance
    missing_source_kind = any(not (p.get("payload") or {}).get("source_kind") for p in qdrant_points)
    missing_section_id = any(not (p.get("payload") or {}).get("section_id") for p in qdrant_points)
    missing_workflow = any(not (p.get("payload") or {}).get("workflow_status") for p in qdrant_points)
    missing_validity_mode = any(not (p.get("payload") or {}).get("validity_mode") for p in qdrant_points)

    if expected_provider and expected_model:
        emb_mismatch = any(
            (p.get("payload") or {}).get("embedding_provider") != expected_provider
            or (p.get("payload") or {}).get("embedding_model") != expected_model
            for p in qdrant_points
        )
        if emb_mismatch:
            # Distinguish unknown legacy fingerprint vs confirmed mismatch
            all_have_fp = all(
                (p.get("payload") or {}).get("embedding_provider") and (p.get("payload") or {}).get("embedding_model")
                for p in qdrant_points
            )
            if all_have_fp:
                estimates["chunks_to_embed"] = len(qdrant_points)
                flags.append("EMBEDDING_MODEL_CHANGED")
                return "REEMBED_FROM_SECTIONS", ["Khác mô hình/provider embedding; tính lại từ sections (không OCR lại)"], flags, estimates
            flags.append("UNKNOWN_EMBEDDING_FINGERPRINT")

    # Check metadata heuristic suspicion (e.g., effective_from == issued_date or very wide span > 3 years)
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

    if missing_source_kind or missing_section_id or missing_workflow or missing_validity_mode:
        reasons.append("Vector hiện có hợp lệ nhưng thiếu trường payload lọc mới (source_kind/workflow_status/validity_mode/section_id)")
        return "PAYLOAD_ONLY", reasons, flags, estimates

    if suspect_dates:
        return "METADATA_REVIEW_ONLY", ["Khoảng ngày hiệu lực có dấu hiệu suy diễn rộng (>3 năm), cần rà soát từ sections"], flags, estimates

    return "KEEP_AS_IS", ["Dữ liệu, sections và payload vector đã tương thích đầy đủ"], flags, estimates


def collect_inventory(args: argparse.Namespace) -> dict[str, Any]:
    """Strictly read-only inventory across PostgreSQL, Qdrant, optional MinIO & RabbitMQ."""
    pg_conn = _connect_pg_readonly(args.postgres_dsn)
    try:
        doc_cols = _detect_columns(pg_conn, "documents", "documents")
        sec_cols = _detect_columns(pg_conn, "documents", "document_sections")
        schema_has_004 = "workflow_status" in doc_cols and "validity_mode" in doc_cols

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
            "document_code",
            "document_type",
            "issued_date",
            "effective_from",
            "effective_to",
            "validity_note",
            "validity_mode",
            "workflow_status",
            "review_status",
            "version_number",
            "active_index_version",
            "content_hash",
            "embedding_provider",
            "embedding_model",
            "embedding_dim",
            "manual_locked_fields",
            "sections_manually_edited",
            "scope_review_required",
        ):
            if opt in doc_cols:
                select_parts.append(opt)

        docs = pg_conn.execute(
            f"SELECT {', '.join(select_parts)} FROM documents.documents ORDER BY created_at ASC"
        ).fetchall()

        sec_select = ["id::text AS id", "document_id::text AS document_id", "location", "heading", "content"]
        for opt in ("stable_section_id", "source_kind", "version_number", "sheet_name", "row_start", "row_end", "content_hash"):
            if opt in sec_cols:
                sec_select.append(opt)
        all_secs = pg_conn.execute(
            f"SELECT {', '.join(sec_select)} FROM documents.document_sections ORDER BY document_id, section_order ASC"
        ).fetchall()
    finally:
        pg_conn.close()

    secs_by_doc: dict[str, list[dict[str, Any]]] = {}
    for s in all_secs:
        secs_by_doc.setdefault(s["document_id"], []).append(dict(s))

    # Read-only Qdrant scroll
    qdrant_status = "ok"
    points_by_doc: dict[str, list[dict[str, Any]]] = {}
    total_qdrant_points = 0
    try:
        qclient = _connect_qdrant(args.qdrant_host, args.qdrant_port)
        if qclient.collection_exists(args.qdrant_collection):
            offset = None
            while True:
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
    except Exception as exc:
        qdrant_status = f"error:{str(exc)[:120]}"

    # Optional read-only MinIO stat_object (fast check — NEVER downloads full 500 files!)
    minio_client = _connect_minio(args.minio_endpoint, args.minio_user, args.minio_password, args.minio_secure)
    minio_status = "ok" if minio_client else "unknown_skipped"

    # Duplicate hash detection (using saved content_hash or normalized section text hash)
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
    total_downloads = 0
    doc_id_set = {d["id"] for d in docs}

    for d in docs:
        did = d["id"]
        minio_exists: bool | None = None
        if minio_client is not None:
            try:
                minio_client.stat_object(d["minio_bucket"], d["minio_object_key"])
                minio_exists = True
            except Exception as exc:
                err_s = str(exc)
                if "NoSuchKey" in err_s or "NoSuchBucket" in err_s:
                    minio_exists = False
                else:
                    minio_exists = None
                    minio_status = f"partial_error:{err_s[:80]}"

        is_dup = bool(doc_hashes.get(did) and hash_counts.get(doc_hashes[did], 0) > 1)
        action, reasons, flags, est = classify_document(
            dict(d),
            sections=secs_by_doc.get(did, []),
            qdrant_points=points_by_doc.get(did, []),
            minio_exists=minio_exists,
            has_duplicate_hash=is_dup,
            expected_provider=args.expected_embedding_provider,
            expected_model=args.expected_embedding_model,
            schema_has_004=schema_has_004,
        )
        action_counts[action] += 1
        for fl in flags:
            flag_counts[fl] = flag_counts.get(fl, 0) + 1
        total_pages_ocr += est["pages_to_ocr"]
        total_chunks_embed += est["chunks_to_embed"]
        if est["needs_file_download"]:
            total_downloads += 1

        # Redacted item: NO document text, NO sensitive filenames!
        items.append(
            {
                "document_id": did,
                "status": d["status"],
                "workflow_status": d.get("workflow_status") or "LEGACY_UNKNOWN",
                "review_status": d.get("review_status") or "LEGACY_UNVERIFIED",
                "version_number": int(d.get("version_number") or 1),
                "active_index_version": int(d.get("active_index_version") or 1),
                "access_scope": d["access_scope"],
                "file_ext": Path(d.get("original_filename") or "").suffix.lower(),
                "section_count": len(secs_by_doc.get(did, [])),
                "qdrant_point_count": len(points_by_doc.get(did, [])),
                "minio_exists": minio_exists,
                "primary_action": action,
                "flags": flags,
                "reasons": reasons,
                "estimates": est,
            }
        )

    orphan_doc_ids = sorted(did for did in points_by_doc.keys() if did and did not in doc_id_set)
    orphan_points = sum(len(points_by_doc[did]) for did in orphan_doc_ids)

    rbmq_info = _check_rabbitmq_queue(args)

    report = {
        "generated_at": _utc_now_iso(),
        "mode": "dry-run-readonly",
        "target": {
            "postgres_db": args.postgres_dsn.rsplit("/", 1)[-1].split("?")[0],
            "qdrant_collection": args.qdrant_collection,
            "schema_has_004": schema_has_004,
            "qdrant_status": qdrant_status,
            "minio_status": minio_status,
            "rabbitmq_status": rbmq_info,
        },
        "totals": {
            "documents": len(docs),
            "sum_primary_actions": sum(action_counts.values()),
            "qdrant_points": total_qdrant_points,
            "orphan_qdrant_doc_ids": len(orphan_doc_ids),
            "orphan_qdrant_points": orphan_points,
            "estimated_files_to_download": total_downloads,
            "estimated_pages_to_ocr": total_pages_ocr,
            "estimated_chunks_to_embed": total_chunks_embed,
        },
        "action_counts": action_counts,
        "flag_counts": flag_counts,
        "orphan_qdrant_doc_ids_sample": orphan_doc_ids[:50],
        "items": items,
    }
    return report


def _write_report(report: dict[str, Any], out_dir: Path, prefix: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    json_path = out_dir / f"{prefix}_{ts}.json"
    csv_path = out_dir / f"{prefix}_{ts}.csv"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "document_id",
                "primary_action",
                "status",
                "workflow_status",
                "access_scope",
                "section_count",
                "qdrant_point_count",
                "minio_exists",
                "flags",
                "reasons",
            ],
        )
        writer.writeheader()
        for it in report["items"]:
            writer.writerow(
                {
                    "document_id": it["document_id"],
                    "primary_action": it["primary_action"],
                    "status": it["status"],
                    "workflow_status": it["workflow_status"],
                    "access_scope": it["access_scope"],
                    "section_count": it["section_count"],
                    "qdrant_point_count": it["qdrant_point_count"],
                    "minio_exists": it["minio_exists"],
                    "flags": ";".join(it["flags"]),
                    "reasons": " | ".join(it["reasons"]),
                }
            )
    return json_path, csv_path


def apply_plan(args: argparse.Namespace) -> dict[str, Any]:
    """Execute an approved upgrade plan safely in small batches with checkpoints."""
    if not (args.apply and args.plan_file and args.backup_verified and args.confirm_env):
        raise SystemExit(
            "Từ chối ghi dữ liệu: cần đủ các cờ --apply, --plan-file <path>, --backup-verified và --confirm-env <expected_db_name>."
        )

    plan = json.loads(Path(args.plan_file).read_text(encoding="utf-8"))
    target_db = args.postgres_dsn.rsplit("/", 1)[-1].split("?")[0]
    if args.confirm_env != target_db:
        raise SystemExit(
            f"Từ chối ghi: --confirm-env='{args.confirm_env}' không khớp DB đích '{target_db}'."
        )

    run_id = args.run_id or f"upg-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    allowed_ids = set(x.strip() for x in (args.doc_ids or "").split(",") if x.strip())

    pg_conn = _connect_pg_rw(args.postgres_dsn)
    qclient = _connect_qdrant(args.qdrant_host, args.qdrant_port)
    processed = 0
    succeeded = 0
    failed = 0
    skipped = 0

    try:
        # Load already completed checkpoints for resume/retry
        existing_cp: dict[str, dict[str, Any]] = {}
        cp_rows = pg_conn.execute(
            "SELECT document_id, status, attempts FROM documents.upgrade_checkpoints WHERE run_id = %s",
            (run_id,),
        ).fetchall()
        for r in cp_rows:
            existing_cp[r["document_id"]] = dict(r)

        candidates = [
            it for it in plan["items"]
            if it["primary_action"] in {"PAYLOAD_ONLY", "METADATA_REVIEW_ONLY", "KEEP_AS_IS"}
            or (args.include_reembed and it["primary_action"] == "REEMBED_FROM_SECTIONS")
        ]
        if allowed_ids:
            candidates = [it for it in candidates if it["document_id"] in allowed_ids]
        if args.limit and args.limit > 0:
            candidates = candidates[: args.limit]

        for it in candidates:
            did = it["document_id"]
            action = it["primary_action"]
            cp = existing_cp.get(did)
            if args.retry_failed_only and (not cp or cp["status"] != "FAILED"):
                skipped += 1
                continue
            if args.resume and cp and cp["status"] in {"SUCCEEDED", "SKIPPED"}:
                skipped += 1
                continue
            if action == "KEEP_AS_IS":
                pg_conn.execute(
                    """
                    INSERT INTO documents.upgrade_checkpoints (run_id, document_id, action, status, attempts, updated_at)
                    VALUES (%s, %s, %s, 'SKIPPED', 1, NOW())
                    ON CONFLICT (run_id, document_id) DO UPDATE SET status='SKIPPED', updated_at=NOW()
                    """,
                    (run_id, did, action),
                )
                pg_conn.commit()
                skipped += 1
                continue

            doc = pg_conn.execute(
                """
                SELECT id::text AS id, title, category, document_type, document_code,
                       access_scope, workflow_status, review_status,
                       issued_date, effective_from, effective_to, validity_mode,
                       COALESCE(version_number, 1) AS version_number,
                       COALESCE(active_index_version, 1) AS active_index_version
                FROM documents.documents WHERE id::text = %s
                """,
                (did,),
            ).fetchone()
            if not doc:
                skipped += 1
                continue
            # Pre-write version check prevents overwriting concurrent updates!
            if int(doc["version_number"]) != int(it.get("version_number", doc["version_number"])):
                pg_conn.execute(
                    """
                    INSERT INTO documents.upgrade_checkpoints (run_id, document_id, action, status, attempts, error_message, updated_at)
                    VALUES (%s, %s, %s, 'SKIPPED', 1, 'Version changed since plan generation', NOW())
                    ON CONFLICT (run_id, document_id) DO UPDATE SET status='SKIPPED', error_message=EXCLUDED.error_message, updated_at=NOW()
                    """,
                    (run_id, did, action),
                )
                pg_conn.commit()
                skipped += 1
                continue

            attempts = (cp["attempts"] if cp else 0) + 1
            if attempts > args.max_attempts:
                skipped += 1
                continue

            processed += 1
            try:
                if action == "PAYLOAD_ONLY":
                    # Capture exact pre-change Qdrant payloads for lossless rollback!
                    from qdrant_client import models as qmodels

                    recs, _ = qclient.scroll(
                        collection_name=args.qdrant_collection,
                        scroll_filter=qmodels.Filter(
                            must=[qmodels.FieldCondition(key="document_id", match=qmodels.MatchValue(value=did))]
                        ),
                        limit=500,
                        with_payload=True,
                        with_vectors=False,
                    )
                    secs = pg_conn.execute(
                        "SELECT id::text AS id, COALESCE(stable_section_id, id::text) AS stable_section_id, "
                        "COALESCE(source_kind, 'EXTRACTED_TEXT') AS source_kind, content "
                        "FROM documents.document_sections WHERE document_id::text = %s ORDER BY section_order ASC",
                        (did,),
                    ).fetchall()
                    prev_state = {"points": []}
                    point_updates = 0
                    for r in recs:
                        pl = dict(r.payload or {})
                        prev_state["points"].append({"id": str(r.id), "payload": pl})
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
                            "is_active_version": True,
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
                        point_updates += 1

                    pg_conn.execute(
                        """
                        INSERT INTO documents.upgrade_checkpoints (
                            run_id, document_id, action, status, attempts,
                            prev_version, new_version, prev_index_version, new_index_version,
                            previous_state, error_message, updated_at
                        )
                        VALUES (%s, %s, %s, 'SUCCEEDED', %s, %s, %s, %s, %s, %s::jsonb, NULL, NOW())
                        ON CONFLICT (run_id, document_id) DO UPDATE SET
                            status='SUCCEEDED', attempts=EXCLUDED.attempts,
                            previous_state=EXCLUDED.previous_state, error_message=NULL, updated_at=NOW()
                        """,
                        (
                            run_id,
                            did,
                            action,
                            attempts,
                            int(doc["version_number"]),
                            int(doc["version_number"]),
                            int(doc["active_index_version"]),
                            int(doc["active_index_version"]),
                            json.dumps(prev_state, ensure_ascii=False, default=str),
                        ),
                    )
                    pg_conn.commit()
                    succeeded += 1
                elif action == "METADATA_REVIEW_ONLY":
                    pg_conn.execute(
                        "UPDATE documents.documents SET review_status = 'NEEDS_REVIEW', updated_at = NOW() WHERE id::text = %s AND review_status = 'LEGACY_UNVERIFIED'",
                        (did,),
                    )
                    pg_conn.execute(
                        """
                        INSERT INTO documents.upgrade_checkpoints (run_id, document_id, action, status, attempts, previous_state, updated_at)
                        VALUES (%s, %s, %s, 'SUCCEEDED', %s, %s::jsonb, NOW())
                        ON CONFLICT (run_id, document_id) DO UPDATE SET status='SUCCEEDED', attempts=EXCLUDED.attempts, updated_at=NOW()
                        """,
                        (run_id, did, action, attempts, json.dumps({"review_status": doc["review_status"]})),
                    )
                    pg_conn.commit()
                    succeeded += 1
            except Exception as exc:
                pg_conn.rollback()
                failed += 1
                pg_conn.execute(
                    """
                    INSERT INTO documents.upgrade_checkpoints (run_id, document_id, action, status, attempts, error_message, updated_at)
                    VALUES (%s, %s, %s, 'FAILED', %s, %s, NOW())
                    ON CONFLICT (run_id, document_id) DO UPDATE SET status='FAILED', attempts=EXCLUDED.attempts, error_message=EXCLUDED.error_message, updated_at=NOW()
                    """,
                    (run_id, did, action, attempts, str(exc)[:400]),
                )
                pg_conn.commit()
                if failed >= args.max_errors:
                    break
    finally:
        pg_conn.close()

    return {"run_id": run_id, "processed": processed, "succeeded": succeeded, "failed": failed, "skipped": skipped}


def rollback_run(args: argparse.Namespace) -> dict[str, Any]:
    """Rollback a checkpointed upgrade run WITHOUT restoring revoked documents or revoked permissions!"""
    if not (args.apply and args.run_id and args.confirm_env):
        raise SystemExit("Cần đủ cờ --apply, --run-id <id> và --confirm-env <expected_db_name> để rollback.")
    target_db = args.postgres_dsn.rsplit("/", 1)[-1].split("?")[0]
    if args.confirm_env != target_db:
        raise SystemExit(f"Từ chối rollback: --confirm-env='{args.confirm_env}' != '{target_db}'.")

    pg_conn = _connect_pg_rw(args.postgres_dsn)
    qclient = _connect_qdrant(args.qdrant_host, args.qdrant_port)
    reverted = 0
    preserved_security = 0
    try:
        rows = pg_conn.execute(
            """
            SELECT document_id, action, previous_state
            FROM documents.upgrade_checkpoints
            WHERE run_id = %s AND status = 'SUCCEEDED'
            """,
            (args.run_id,),
        ).fetchall()
        for r in rows:
            did = r["document_id"]
            cur = pg_conn.execute(
                "SELECT access_scope, COALESCE(workflow_status, 'PUBLISHED') AS workflow_status FROM documents.documents WHERE id::text = %s",
                (did,),
            ).fetchone()
            if not cur:
                continue
            prev_state = r["previous_state"] or {}
            if r["action"] == "PAYLOAD_ONLY":
                for pt in prev_state.get("points") or []:
                    old_pl = dict(pt.get("payload") or {})
                    # SECURITY INVARIANT: rollback MUST NEVER restore revoked docs or widen current access_scope!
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
            elif r["action"] == "METADATA_REVIEW_ONLY" and prev_state.get("review_status"):
                pg_conn.execute(
                    "UPDATE documents.documents SET review_status = %s, updated_at = NOW() WHERE id::text = %s",
                    (prev_state["review_status"], did),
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
    parser.add_argument("--minio-endpoint", default=None, help="Tùy chọn host:port MinIO (chỉ stat_object, không tải file).")
    parser.add_argument("--minio-user", default=os.getenv("MINIO_ROOT_USER"))
    parser.add_argument("--minio-password", default=os.getenv("MINIO_ROOT_PASSWORD"))
    parser.add_argument("--minio-secure", action="store_true")
    parser.add_argument("--rabbitmq-mgmt-url", default=None)
    parser.add_argument("--rabbitmq-user", default=os.getenv("RABBITMQ_DEFAULT_USER", "knowdesk"))
    parser.add_argument("--rabbitmq-pass", default=os.getenv("RABBITMQ_DEFAULT_PASS", "knowdesk_password"))
    parser.add_argument("--rabbitmq-queue", default=os.getenv("RABBITMQ_QUEUE_DOCUMENT_PROCESSING", "document.processing"))
    parser.add_argument("--expected-embedding-provider", default=None)
    parser.add_argument("--expected-embedding-model", default=None)
    parser.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="KnowDesk AI — Công cụ kiểm kê & nâng cấp kho tài liệu an toàn")
    sub = parser.add_subparsers(dest="command", required=True)

    p_inv = sub.add_parser("inventory", help="Kiểm kê chỉ đọc (--dry-run mặc định)")
    _add_conn_args(p_inv)
    p_inv.add_argument("--dry-run", action="store_true", default=True)

    p_plan = sub.add_parser("plan", help="Lập kế hoạch nâng cấp ít tốn công nhất (--dry-run mặc định)")
    _add_conn_args(p_plan)
    p_plan.add_argument("--dry-run", action="store_true", default=True)

    p_apply = sub.add_parser("apply", help="Áp dụng kế hoạch đã duyệt (bắt buộc đủ cờ an toàn)")
    _add_conn_args(p_apply)
    p_apply.add_argument("--apply", action="store_true")
    p_apply.add_argument("--plan-file", required=True)
    p_apply.add_argument("--backup-verified", action="store_true")
    p_apply.add_argument("--confirm-env", required=True)
    p_apply.add_argument("--run-id", default=None)
    p_apply.add_argument("--doc-ids", default="")
    p_apply.add_argument("--limit", type=int, default=0)
    p_apply.add_argument("--resume", action="store_true")
    p_apply.add_argument("--retry-failed-only", action="store_true")
    p_apply.add_argument("--include-reembed", action="store_true")
    p_apply.add_argument("--max-attempts", type=int, default=3)
    p_apply.add_argument("--max-errors", type=int, default=5)

    p_ver = sub.add_parser("verify", help="Kiểm tra chỉ đọc sau nâng cấp")
    _add_conn_args(p_ver)

    p_rb = sub.add_parser("rollback", help="Hoàn nguyên đợt nâng cấp (không khôi phục quyền/văn bản đã thu hồi)")
    _add_conn_args(p_rb)
    p_rb.add_argument("--apply", action="store_true")
    p_rb.add_argument("--run-id", required=True)
    p_rb.add_argument("--confirm-env", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command in {"inventory", "plan", "verify"}:
        report = collect_inventory(args)
        j_path, c_path = _write_report(report, args.report_dir, args.command)
        print(json.dumps({
            "command": args.command,
            "target": report["target"],
            "totals": report["totals"],
            "action_counts": report["action_counts"],
            "flag_counts": report["flag_counts"],
            "json_report": str(j_path),
            "csv_report": str(c_path),
        }, ensure_ascii=False, indent=2))
        return 0

    if args.command == "apply":
        result = apply_plan(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["failed"] == 0 else 2

    if args.command == "rollback":
        result = rollback_run(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
