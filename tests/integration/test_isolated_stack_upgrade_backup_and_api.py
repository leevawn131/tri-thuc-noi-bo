"""Committed isolated Docker integration suite for KnowDesk AI.

Verifies against the isolated `knowdesk-test` stack (docker-compose.test.yml):
  1. Idempotent migrations for identity (001..004), document (001..005), conversation (001..003).
  2. Real backup & restore rehearsal: TTY-free pg_dump/pg_restore, binary Qdrant .snapshot download/restore,
     MinIO object archive/restore with byte-for-byte SHA-256 verification, and _verify_backup_manifest guards.
  3. Legacy CLI knowledge_upgrade.py end-to-end: dual-detector sub_actions, auto-apply exclusion of
     METADATA_REVIEW_ONLY & CONFLICT_OR_DUPLICATE, zero OCR/embed/model/Qdrant-write budgets on derived-only
     batches, target resolution (RESOLVED vs AMBIGUOUS), surgical rollback, and deep verify_against_baseline.
  4. 4-step recoverable index cutover crash points, mid-cutover verify_evidence fence, concurrent revoke/version
     bump protection, and cumulative --resume / --max-model-calls budget enforcement.

Run with:
  docker compose -f docker-compose.test.yml -p knowdesk-test up -d
  .venv/bin/pytest -v tests/integration/test_isolated_stack_upgrade_backup_and_api.py
  docker compose -f docker-compose.test.yml -p knowdesk-test down -v

Hard safety guard: ABORTS immediately if any DSN/port/name resembles the live stack.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import http.server
import importlib
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import tarfile
import threading
from types import SimpleNamespace
import uuid

import httpx
from minio import Minio
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
import pytest
from qdrant_client import QdrantClient, models as qmodels

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import knowledge_upgrade as upgrade_mod  # noqa: E402

TEST_PG_HOST = "127.0.0.1"
TEST_PG_PORT = 15432
TEST_PG_DB = "knowdesk_ai_test"
TEST_PG_USER = "knowdesk_test"
TEST_PG_PASS = "knowdesk_test_password"
TEST_PG_DSN = f"postgresql://{TEST_PG_USER}:{TEST_PG_PASS}@{TEST_PG_HOST}:{TEST_PG_PORT}/{TEST_PG_DB}"

TEST_QDRANT_HOST = "127.0.0.1"
TEST_QDRANT_PORT = 16333
TEST_QDRANT_COL = "knowdesk_test_col"
TEST_QDRANT_RESTORE_COL = "knowdesk_restore_check"

TEST_MINIO_ENDPOINT = "127.0.0.1:19000"
TEST_MINIO_USER = "knowdesk_test_minio"
TEST_MINIO_PASS = "knowdesk_test_minio_password"
TEST_MINIO_BUCKET = "knowdesk-test-bucket"
TEST_MINIO_RESTORE_BUCKET = "knowdesk-test-restore-check"

TEST_RABBITMQ_PORT = 25672


def _assert_strictly_isolated_targets() -> None:
    forbidden_ports = {5432, 6333, 9000, 5672}
    for p in (TEST_PG_PORT, TEST_QDRANT_PORT, int(TEST_MINIO_ENDPOINT.split(":")[1]), TEST_RABBITMQ_PORT):
        assert p not in forbidden_ports, f"SAFETY ABORT: forbidden live port {p}"
    assert TEST_PG_DB != "knowdesk_ai"
    assert TEST_QDRANT_COL != "knowdesk_documents_qwen3_4b"
    assert TEST_MINIO_BUCKET != "knowdesk-documents"


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


_assert_strictly_isolated_targets()

pytestmark = pytest.mark.skipif(
    not (
        _port_open(TEST_PG_HOST, TEST_PG_PORT)
        and _port_open(TEST_QDRANT_HOST, TEST_QDRANT_PORT)
        and _port_open("127.0.0.1", 19000)
    ),
    reason="Isolated knowdesk-test stack (15432/16333/19000) is not running.",
)


@contextmanager
def _mount_doc_service():
    svc_path = str(ROOT / "backend" / "document-service")
    saved = {k: v for k, v in list(sys.modules.items()) if k == "app" or k.startswith("app.")}
    for k in list(saved.keys()):
        sys.modules.pop(k, None)
    sys.path.insert(0, svc_path)
    try:
        yield
    finally:
        for k in list(sys.modules.items()):
            pass
        for k in [k for k in list(sys.modules.keys()) if k == "app" or k.startswith("app.")]:
            sys.modules.pop(k, None)
        sys.modules.update(saved)
        if svc_path in sys.path:
            sys.path.remove(svc_path)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _apply_all_migrations(dsn: str) -> None:
    _assert_strictly_isolated_targets()
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        for svc in ("identity-service", "document-service", "conversation-service"):
            mig_dir = ROOT / "backend" / svc / "app" / "migrations"
            for sql_file in sorted(mig_dir.glob("*.sql")):
                conn.execute(sql_file.read_text(encoding="utf-8"))
    finally:
        conn.close()


def _reset_test_documents() -> None:
    _assert_strictly_isolated_targets()
    with psycopg.connect(TEST_PG_DSN, autocommit=True) as conn:
        conn.execute(
            "TRUNCATE TABLE documents.upgrade_checkpoints, documents.document_relations, "
            "documents.document_structure_nodes, documents.document_revisions, "
            "documents.processing_logs, documents.document_sections, documents.documents CASCADE"
        )
    qclient = QdrantClient(host=TEST_QDRANT_HOST, port=TEST_QDRANT_PORT, timeout=30.0)
    for col in (TEST_QDRANT_COL, TEST_QDRANT_RESTORE_COL):
        if qclient.collection_exists(col):
            qclient.delete_collection(col)
    qclient.create_collection(
        collection_name=TEST_QDRANT_COL,
        vectors_config=qmodels.VectorParams(size=4, distance=qmodels.Distance.COSINE),
    )
    mclient = Minio(TEST_MINIO_ENDPOINT, access_key=TEST_MINIO_USER, secret_key=TEST_MINIO_PASS, secure=False)
    for bucket in (TEST_MINIO_BUCKET, TEST_MINIO_RESTORE_BUCKET):
        if mclient.bucket_exists(bucket):
            for obj in list(mclient.list_objects(bucket, recursive=True)):
                mclient.remove_object(bucket, obj.object_name)
        else:
            mclient.make_bucket(bucket)


def _seed_doc(
    conn,
    qclient: QdrantClient,
    mclient: Minio,
    *,
    doc_id: str,
    code: str | None,
    title: str,
    sections: list[tuple[str, str, str]],
    access_scope: str = "ALL",
    effective_from: str = "2024-01-01",
    effective_to: str | None = None,
    issued_date: str = "2024-01-01",
    content_hash: str | None = None,
    file_bytes: bytes | None = None,
    vector: list[float] | None = None,
    embedding_provider: str = "ollama",
    embedding_model: str = "qwen3-embedding:4b",
    index_version: int = 1,
) -> dict:
    raw = file_bytes or f"Synthetic content for {title} ({code})".encode("utf-8")
    obj_key = f"{doc_id}/source.txt"
    mclient.put_object(
        TEST_MINIO_BUCKET, obj_key, io.BytesIO(raw), length=len(raw), content_type="text/plain"
    )
    doc_hash = content_hash or _sha256_bytes("\n".join(c for _, _, c in sections).encode("utf-8"))[:32]
    conn.execute(
        """
        INSERT INTO documents.documents (
            id, title, original_filename, category, document_code, document_type,
            issuing_body, issued_date, effective_from, effective_to, validity_mode,
            access_scope, status, workflow_status, review_status,
            version_number, active_index_version, content_hash,
            embedding_provider, embedding_model, embedding_dim,
            source, mime_type, file_size_bytes, minio_bucket, minio_object_key, needs_ocr, ocr_used, uploaded_by
        )
        VALUES (
            %s::uuid, %s, %s, 'Quy định', %s, 'Quy định',
            'Trường Đại học Vinh', %s, %s, %s, %s,
            %s, 'INDEXED', 'PUBLISHED', 'APPROVED',
            1, %s, %s,
            %s, %s, 4,
            'Tải lên trực tiếp', 'text/plain', %s, %s, %s, FALSE, FALSE,
            '00000000-0000-0000-0000-000000000001'::uuid
        )
        """,
        (
            doc_id, title, f"{doc_id}.txt", code,
            issued_date, effective_from, effective_to, "BOUNDED" if effective_to else "START_ONLY",
            access_scope, index_version, doc_hash,
            embedding_provider, embedding_model,
            len(raw), TEST_MINIO_BUCKET, obj_key,
        ),
    )
    vec = vector or [0.25, 0.5, 0.5, 0.25]
    pts = []
    for idx, (loc, heading, content) in enumerate(sections, start=1):
        sec_id = f"{doc_id}-sec-{idx}"
        sec_hash = _sha256_bytes(f"{heading}\n{content}".encode("utf-8"))
        chunk_hash = _sha256_bytes(f"{heading}\n{content}".encode("utf-8"))[:24]
        conn.execute(
            """
            INSERT INTO documents.document_sections (
                document_id, stable_section_id, location, heading, display_heading,
                content, source_kind, version_number, page_number, section_order, content_hash
            )
            VALUES (%s::uuid, %s, %s, %s, %s, %s, 'EXTRACTED_TEXT', 1, %s, %s, %s)
            """,
            (doc_id, sec_id, loc, heading, heading, content, idx, idx, sec_hash),
        )
        pts.append(
            qmodels.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"knowdesk:{doc_id}:v{index_version}:{sec_id}")),
                vector=vec,
                payload={
                    "document_id": doc_id,
                    "doc_title": title,
                    "access_scope": access_scope,
                    "document_version": 1,
                    "index_version": index_version,
                    "is_active_version": True,
                    "workflow_status": "PUBLISHED",
                    "review_status": "APPROVED",
                    "validity_mode": "BOUNDED" if effective_to else "START_ONLY",
                    "source_kind": "EXTRACTED_TEXT",
                    "section_id": sec_id,
                    "stable_section_id": sec_id,
                    "chunk_id": f"{doc_id}:v{index_version}:c{idx - 1}",
                    "chunk_hash": chunk_hash,
                    "location": loc,
                    "heading": heading,
                    "content": content,
                    "embedding_provider": embedding_provider,
                    "embedding_model": embedding_model,
                },
            )
        )
    qclient.upsert(collection_name=TEST_QDRANT_COL, points=pts, wait=True)
    return {"id": doc_id, "code": code, "content_hash": doc_hash, "object_key": obj_key, "sha256": _sha256_bytes(raw)}


def _make_valid_backup_manifest(tmp_path: Path) -> Path:
    pg_dump = tmp_path / "knowdesk_ai_test.dump"
    with pg_dump.open("wb") as f:
        proc = subprocess.run(
            ["docker", "exec", "-i", "knowdesk-test-postgres", "pg_dump", "-U", TEST_PG_USER, "-d", TEST_PG_DB, "-Fc"],
            stdout=f,
            stderr=subprocess.PIPE,
            check=True,
        )
        assert proc.returncode == 0
    assert pg_dump.stat().st_size > 100

    # Binary Qdrant snapshot download
    r_create = httpx.post(f"http://{TEST_QDRANT_HOST}:{TEST_QDRANT_PORT}/collections/{TEST_QDRANT_COL}/snapshots", timeout=30.0)
    r_create.raise_for_status()
    snap_name = r_create.json()["result"]["name"]
    q_snap = tmp_path / f"{TEST_QDRANT_COL}.snapshot"
    with httpx.stream(
        "GET",
        f"http://{TEST_QDRANT_HOST}:{TEST_QDRANT_PORT}/collections/{TEST_QDRANT_COL}/snapshots/{snap_name}",
        timeout=60.0,
    ) as r_dl:
        r_dl.raise_for_status()
        with q_snap.open("wb") as f:
            for chunk in r_dl.iter_bytes():
                f.write(chunk)
    assert q_snap.stat().st_size > 100

    # Export MinIO objects into tar.gz archive
    mclient = Minio(TEST_MINIO_ENDPOINT, access_key=TEST_MINIO_USER, secret_key=TEST_MINIO_PASS, secure=False)
    minio_tar = tmp_path / "minio_test_backup.tar.gz"
    with tarfile.open(minio_tar, "w:gz") as tf:
        for obj in mclient.list_objects(TEST_MINIO_BUCKET, recursive=True):
            resp = mclient.get_object(TEST_MINIO_BUCKET, obj.object_name)
            try:
                data = resp.read()
            finally:
                resp.close()
                resp.release_conn()
            ti = tarfile.TarInfo(name=obj.object_name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))

    manifest_path = tmp_path / "backup_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "restore_verified": True,
                "verified_at": datetime.now(timezone.utc).isoformat(),
                "files": [
                    {"kind": "postgres_dump", "path": str(pg_dump), "sha256": _sha256_file(pg_dump)},
                    {"kind": "qdrant_snapshot", "path": str(q_snap), "sha256": _sha256_file(q_snap)},
                    {"kind": "minio_backup", "path": str(minio_tar), "sha256": _sha256_file(minio_tar)},
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return manifest_path


def _base_ns(**overrides) -> SimpleNamespace:
    defaults = dict(
        postgres_dsn=TEST_PG_DSN,
        qdrant_host=TEST_QDRANT_HOST,
        qdrant_port=TEST_QDRANT_PORT,
        qdrant_collection=TEST_QDRANT_COL,
        minio_endpoint=TEST_MINIO_ENDPOINT,
        minio_user=TEST_MINIO_USER,
        minio_password=TEST_MINIO_PASS,
        minio_secure=False,
        rabbitmq_mgmt_url=None,
        rabbitmq_user="knowdesk_test",
        rabbitmq_pass="knowdesk_test_password",
        rabbitmq_queue="document.processing.test",
        expected_embedding_provider="ollama",
        expected_embedding_model="qwen3-embedding:4b",
        expected_embedding_dim=4,
        expected_doc_count=None,
        scan_relations=True,
        scan_structure=True,
        report_dir=Path("/tmp"),
        apply=False,
        plan_file="",
        backup_manifest="",
        confirm_env="",
        run_id=None,
        doc_ids="",
        allow_ids_file=None,
        pilot=True,
        max_docs=5,
        max_ocr_pages=0,
        max_embed_chunks=0,
        max_model_calls=0,
        max_point_writes=0,
        allow_minio_download=False,
        embedding_endpoint=None,
        internal_token="test-token",
        actor="integration-test",
        resume=False,
        retry_failed_only=False,
        include_reembed=False,
        max_attempts=3,
        max_errors=2,
        baseline_manifest=None,
        allowed_changes_file=None,
        simulate_crash_after_stage=False,
        simulate_crash_after_activate=False,
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def test_01_migrations_idempotent():
    _apply_all_migrations(TEST_PG_DSN)
    _apply_all_migrations(TEST_PG_DSN)  # Idempotency check
    with psycopg.connect(TEST_PG_DSN, row_factory=dict_row) as conn:
        tbls = {
            f"{r['table_schema']}.{r['table_name']}"
            for r in conn.execute(
                "SELECT table_schema, table_name FROM information_schema.tables "
                "WHERE table_schema IN ('identity', 'documents', 'conversations')"
            ).fetchall()
        }
        assert "documents.document_structure_nodes" in tbls
        assert "documents.document_relations" in tbls
        cit_cols = {
            r["column_name"]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema='conversations' AND table_name='citations'"
            ).fetchall()
        }
        assert {"document_code", "clause_path", "stable_section_id", "content_hash"}.issubset(cit_cols)


def test_02_real_backup_and_restore_rehearsal(tmp_path: Path):
    _apply_all_migrations(TEST_PG_DSN)
    _reset_test_documents()
    qclient = QdrantClient(host=TEST_QDRANT_HOST, port=TEST_QDRANT_PORT, timeout=30.0)
    mclient = Minio(TEST_MINIO_ENDPOINT, access_key=TEST_MINIO_USER, secret_key=TEST_MINIO_PASS, secure=False)
    d1 = str(uuid.uuid4())
    with psycopg.connect(TEST_PG_DSN, autocommit=True) as conn:
        seeded = _seed_doc(
            conn, qclient, mclient,
            doc_id=d1, code="100/QĐ-BACKUP", title="Tài liệu sao lưu thử",
            sections=[("Trang 1 · Mục 1", "Điều 1. Học phí", "Mức học phí là 400.000 đồng/tín chỉ.")],
            file_bytes=b"Binary-safe MinIO fixture payload 2026!",
        )

    manifest_path = _make_valid_backup_manifest(tmp_path)
    manifest = upgrade_mod._verify_backup_manifest(str(manifest_path))
    assert manifest["restore_verified"] is True

    # Reject metadata JSON masquerading as Qdrant snapshot
    bad_json = tmp_path / "qdrant_snapshot.json"
    bad_json.write_text('{"result":{"name":"fake"}}', encoding="utf-8")
    bad_manifest = tmp_path / "bad_manifest.json"
    bad_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    bad_data["files"][1] = {"kind": "qdrant_snapshot", "path": str(bad_json), "sha256": _sha256_file(bad_json)}
    bad_manifest.write_text(json.dumps(bad_data), encoding="utf-8")
    with pytest.raises(SystemExit, match="snapshot"):
        upgrade_mod._verify_backup_manifest(str(bad_manifest))

    # 1) Restore PostgreSQL dump into separate DB knowdesk_ai_restore_check
    pg_dump_path = Path(manifest["files"][0]["path"])
    subprocess.run(
        ["docker", "exec", "knowdesk-test-postgres", "dropdb", "--if-exists", "-U", TEST_PG_USER, "knowdesk_ai_restore_check"],
        check=True,
    )
    subprocess.run(
        ["docker", "exec", "knowdesk-test-postgres", "createdb", "-U", TEST_PG_USER, "knowdesk_ai_restore_check"],
        check=True,
    )
    with pg_dump_path.open("rb") as f:
        subprocess.run(
            [
                "docker", "exec", "-i", "knowdesk-test-postgres", "pg_restore",
                "-U", TEST_PG_USER, "-d", "knowdesk_ai_restore_check",
                "--clean", "--if-exists", "--exit-on-error",
            ],
            stdin=f,
            check=True,
        )
    restore_dsn = f"postgresql://{TEST_PG_USER}:{TEST_PG_PASS}@{TEST_PG_HOST}:{TEST_PG_PORT}/knowdesk_ai_restore_check"
    with psycopg.connect(restore_dsn, row_factory=dict_row) as rconn:
        row = rconn.execute("SELECT id::text AS id, content_hash FROM documents.documents").fetchone()
        assert row["id"] == d1
        assert row["content_hash"] == seeded["content_hash"]
    subprocess.run(
        ["docker", "exec", "knowdesk-test-postgres", "dropdb", "--if-exists", "-U", TEST_PG_USER, "knowdesk_ai_restore_check"],
        check=True,
    )

    # 2) Restore real binary Qdrant .snapshot into separate collection knowdesk_restore_check
    q_snap_path = Path(manifest["files"][1]["path"])
    with q_snap_path.open("rb") as f:
        r_up = httpx.post(
            f"http://{TEST_QDRANT_HOST}:{TEST_QDRANT_PORT}/collections/{TEST_QDRANT_RESTORE_COL}/snapshots/upload?priority=snapshot",
            files={"snapshot": (q_snap_path.name, f, "application/octet-stream")},
            timeout=60.0,
        )
        r_up.raise_for_status()
    restored_pts, _ = qclient.scroll(collection_name=TEST_QDRANT_RESTORE_COL, limit=20, with_payload=True)
    assert len(restored_pts) == 1
    assert restored_pts[0].payload["document_id"] == d1

    # 3) Restore MinIO archive into separate bucket & verify SHA-256 byte-for-byte
    minio_tar_path = Path(manifest["files"][2]["path"])
    with tarfile.open(minio_tar_path, "r:gz") as tf:
        for member in tf.getmembers():
            extracted = tf.extractfile(member)
            assert extracted is not None
            data = extracted.read()
            mclient.put_object(TEST_MINIO_RESTORE_BUCKET, member.name, io.BytesIO(data), length=len(data))
    resp = mclient.get_object(TEST_MINIO_RESTORE_BUCKET, seeded["object_key"])
    try:
        assert _sha256_bytes(resp.read()) == seeded["sha256"]
    finally:
        resp.close()
        resp.release_conn()


@pytest.fixture
def idle_test_queue(monkeypatch):
    # This stack has no worker declaring a queue. Only the management API is mocked.
    monkeypatch.setattr(upgrade_mod, "_check_rabbitmq_queue", lambda _: {
        "status": "ok", "messages_ready": 0, "messages_unacknowledged": 0,
    })


def test_03_legacy_cli_dual_detector_apply_surgical_rollback_and_verify(tmp_path: Path, idle_test_queue):
    _apply_all_migrations(TEST_PG_DSN)
    _reset_test_documents()
    qclient = QdrantClient(host=TEST_QDRANT_HOST, port=TEST_QDRANT_PORT, timeout=30.0)
    mclient = Minio(TEST_MINIO_ENDPOINT, access_key=TEST_MINIO_USER, secret_key=TEST_MINIO_PASS, secure=False)

    d100 = str(uuid.uuid4())
    d150a = str(uuid.uuid4())
    d150b = str(uuid.uuid4())
    d200 = str(uuid.uuid4())
    d_wide = str(uuid.uuid4())
    d_dup1 = str(uuid.uuid4())
    d_dup2 = str(uuid.uuid4())

    with psycopg.connect(TEST_PG_DSN, autocommit=True) as conn:
        _seed_doc(conn, qclient, mclient, doc_id=d100, code="100/QĐ-TEST", title="Quy định gốc 100",
                  sections=[("Trang 1 · Mục 1", "Điều 2. Mức học phí", "Học phí là 400.000 đồng/tín chỉ.")])
        _seed_doc(conn, qclient, mclient, doc_id=d150a, code="150/QĐ-TEST", title="Quy định 150 bản A",
                  issued_date="2024-03-01", effective_from="2024-03-01",
                  sections=[("Trang 1 · Mục 1", "Điều 1. Quy định A", "Nội dung văn bản A.")])
        _seed_doc(conn, qclient, mclient, doc_id=d150b, code="150/QĐ-TEST", title="Quy định 150 bản B",
                  issued_date="2024-04-01", effective_from="2024-04-01",
                  sections=[("Trang 1 · Mục 1", "Điều 1. Quy định B", "Nội dung văn bản B.")])
        _seed_doc(
            conn, qclient, mclient, doc_id=d200, code="200/QĐ-TEST", title="Sửa đổi 100 và dẫn 150",
            effective_from="2025-01-01",
            sections=[
                (
                    "Trang 1 · Mục 1",
                    "2",  # Broken heading to trigger structure detector too!
                    "Căn cứ Quyết định số 100/QĐ-TEST ngày 01/01/2024 và Quyết định số 150/QĐ-TEST.\n"
                    "Điều 1. Sửa đổi Điều 2 của Quyết định số 100/QĐ-TEST: mức học phí mới là 450.000 đồng/tín chỉ.\n"
                    "1. Khoản một áp dụng toàn trường.",
                )
            ],
        )
        # Pre-existing manual structure node on d200 that rollback MUST NEVER delete!
        conn.execute(
            """
            INSERT INTO documents.document_structure_nodes (
                document_id, version_number, stable_node_id, node_type, clause_path,
                norm_clause_key, display_label, node_order, source_method, confidence
            )
            VALUES (%s::uuid, 1, 'manual-preexisting-node', 'ARTICLE', 'Điều thủ công', 'manual_0', 'Điều thủ công', 99, 'manual', 1.0)
            """,
            (d200,),
        )
        # Wide-date doc (METADATA_REVIEW_ONLY -> excluded from auto-apply!)
        _seed_doc(conn, qclient, mclient, doc_id=d_wide, code="600/QĐ-WIDE", title="Văn bản khoảng ngày rộng",
                  effective_from="2020-01-01", effective_to="2027-01-01",
                  sections=[("Trang 1 · Mục 1", "Nội dung", "Nội dung khác biệt khoảng ngày rộng.")])
        # Duplicate-hash docs (CONFLICT_OR_DUPLICATE -> excluded from auto-apply!)
        dup_text = "Nội dung trùng lặp chính xác giữa hai tài liệu."
        _seed_doc(conn, qclient, mclient, doc_id=d_dup1, code="700/QĐ-DUP1", title="Bản trùng 1",
                  content_hash="SAME_HASH_123", sections=[("Trang 1 · Mục 1", "Nội dung", dup_text)])
        _seed_doc(conn, qclient, mclient, doc_id=d_dup2, code="700/QĐ-DUP2", title="Bản trùng 2",
                  content_hash="SAME_HASH_123", sections=[("Trang 1 · Mục 1", "Nội dung", dup_text)])

    # 1. Read-only inventory/plan
    plan = upgrade_mod.collect_inventory(_base_ns(report_dir=tmp_path))
    by_id = {it["document_id"]: it for it in plan["items"]}
    assert by_id[d200]["primary_action"] == "RELATIONS_ONLY"
    assert by_id[d200]["sub_actions"] == ["RELATIONS_ONLY", "STRUCTURE_ONLY"]
    assert by_id[d_wide]["primary_action"] == "METADATA_REVIEW_ONLY"
    assert by_id[d_wide]["auto_apply_allowed"] is False
    assert by_id[d_dup1]["primary_action"] == "CONFLICT_OR_DUPLICATE"
    assert by_id[d_dup1]["auto_apply_allowed"] is False

    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    backup_manifest = _make_valid_backup_manifest(tmp_path)

    # 2. Apply derived-only batch with HARD ZERO budgets!
    run_id = "test-derived-run-001"
    apply_res = upgrade_mod.apply_plan(_base_ns(
        apply=True,
        plan_file=str(plan_path),
        backup_manifest=str(backup_manifest),
        confirm_env=TEST_PG_DB,
        run_id=run_id,
        doc_ids=f"{d200},{d_wide},{d_dup1}",
        pilot=True,
        max_docs=5,
        max_ocr_pages=0,
        max_embed_chunks=0,
        max_model_calls=0,
        max_point_writes=0,
    ))
    assert apply_res["failed"] == 0
    assert apply_res["spent"]["ocr_pages"] == 0
    assert apply_res["spent"]["embed_chunks"] == 0
    assert apply_res["spent"]["model_calls"] == 0
    assert apply_res["spent"]["point_writes"] == 0
    statuses = {d["document_id"]: d["status"] for d in apply_res["details"]}
    assert statuses[d200] == "SUCCEEDED"
    assert statuses[d_wide] == "SKIPPED"
    assert statuses[d_dup1] == "SKIPPED"

    with psycopg.connect(TEST_PG_DSN, row_factory=dict_row) as conn:
        rels = conn.execute(
            "SELECT id::text AS id, target_document_id::text AS target_document_id, target_raw_code, "
            "relation_type, resolution_status, approval_status, candidate_target_ids "
            "FROM documents.document_relations WHERE source_document_id::text = %s",
            (d200,),
        ).fetchall()
        assert any(r["target_document_id"] == d100 and r["resolution_status"] == "RESOLVED" and r["approval_status"] == "PROPOSED" for r in rels)
        amb = [r for r in rels if (r["target_raw_code"] or "").startswith("150/")]
        assert amb and all(r["resolution_status"] == "AMBIGUOUS" and set(r["candidate_target_ids"]) == {d150a, d150b} for r in amb)

        nodes_after = conn.execute(
            "SELECT stable_node_id FROM documents.document_structure_nodes WHERE document_id::text = %s",
            (d200,),
        ).fetchall()
        node_ids_after = {n["stable_node_id"] for n in nodes_after}
        assert "manual-preexisting-node" in node_ids_after
        assert len(node_ids_after) > 1  # CLI created new nodes too!

        # Simulate manager approving/editing ONE relation so surgical rollback MUST preserve it!
        keep_rel = next(r for r in rels if r["target_document_id"] == d100)
        conn.execute(
            "UPDATE documents.document_relations SET approval_status='APPROVED', updated_at=created_at + interval '2 seconds' WHERE id::text = %s",
            (keep_rel["id"],),
        )
        conn.commit()

    # 3. Surgical rollback removes ONLY unmodified PROPOSED relations & nodes created by run_id
    rb = upgrade_mod.rollback_run(_base_ns(apply=True, run_id=run_id, confirm_env=TEST_PG_DB, doc_ids=d200))
    assert rb["reverted"] == 1
    with psycopg.connect(TEST_PG_DSN, row_factory=dict_row) as conn:
        rem_rels = conn.execute(
            "SELECT id::text AS id, approval_status FROM documents.document_relations WHERE source_document_id::text = %s",
            (d200,),
        ).fetchall()
        assert len(rem_rels) == 1
        assert rem_rels[0]["id"] == keep_rel["id"]
        assert rem_rels[0]["approval_status"] == "APPROVED"
        rem_nodes = conn.execute(
            "SELECT stable_node_id FROM documents.document_structure_nodes WHERE document_id::text = %s",
            (d200,),
        ).fetchall()
        assert [n["stable_node_id"] for n in rem_nodes] == ["manual-preexisting-node"]

    # 4. Deep verify_against_baseline (unchanged PASS, scope tamper FAIL, point swap FAIL)
    v_ok = upgrade_mod.verify_against_baseline(_base_ns(baseline_manifest=str(plan_path)))
    assert v_ok["ok"] is True

    # Out-of-plan scope mutation -> FAIL
    with psycopg.connect(TEST_PG_DSN, autocommit=True) as conn:
        conn.execute("UPDATE documents.documents SET access_scope='ADMIN_ONLY' WHERE id::text = %s", (d100,))
    v_perm = upgrade_mod.verify_against_baseline(_base_ns(baseline_manifest=str(plan_path)))
    assert v_perm["ok"] is False
    assert any(d100 in iss and "access_scope" in iss for iss in v_perm["issues"])

    # Restore scope, swap Qdrant point ID (-1 + 1) -> FAIL
    with psycopg.connect(TEST_PG_DSN, autocommit=True) as conn:
        conn.execute("UPDATE documents.documents SET access_scope='ALL' WHERE id::text = %s", (d100,))
    old_pts = upgrade_mod._scroll_all_doc_points(qclient, TEST_QDRANT_COL, d100)
    qclient.delete(collection_name=TEST_QDRANT_COL, points_selector=qmodels.PointIdsList(points=[old_pts[0].id]), wait=True)
    qclient.upsert(
        collection_name=TEST_QDRANT_COL,
        points=[qmodels.PointStruct(id=str(uuid.uuid4()), vector=[0.25, 0.5, 0.5, 0.25], payload=old_pts[0].payload)],
        wait=True,
    )
    v_swap = upgrade_mod.verify_against_baseline(_base_ns(baseline_manifest=str(plan_path)))
    assert v_swap["ok"] is False
    assert any(d100 in iss and ("active_point_ids" in iss or "point_digests" in iss) for iss in v_swap["issues"])


def test_04_four_step_cutover_crashes_concurrency_and_resume_budget(tmp_path: Path, idle_test_queue):
    _apply_all_migrations(TEST_PG_DSN)
    _reset_test_documents()
    qclient = QdrantClient(host=TEST_QDRANT_HOST, port=TEST_QDRANT_PORT, timeout=30.0)
    mclient = Minio(TEST_MINIO_ENDPOINT, access_key=TEST_MINIO_USER, secret_key=TEST_MINIO_PASS, secure=False)

    d_cut = str(uuid.uuid4())
    with psycopg.connect(TEST_PG_DSN, autocommit=True) as conn:
        _seed_doc(
            conn, qclient, mclient,
            doc_id=d_cut, code="800/QĐ-CUT", title="Thử đổi phiên bản 4 bước",
            sections=[("Trang 1 · Mục 1", "Điều 1. Nội dung", "Nội dung gốc để đổi chỉ mục an toàn.")],
            embedding_provider="old-prov", embedding_model="old-model",
        )

    # Start tiny local mock embedding server (returns 4-dim vectors, counts calls!)
    embed_calls = {"count": 0}

    class _EmbedHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            embed_calls["count"] += 1
            vecs = [[0.1, 0.2, 0.3, 0.4] for _ in body["texts"]]
            raw = json.dumps({"embeddings": vecs}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _EmbedHandler)
    emb_port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        emb_url = f"http://127.0.0.1:{emb_port}/internal/embed"
        plan = upgrade_mod.collect_inventory(_base_ns(report_dir=tmp_path))
        assert plan["items"][0]["primary_action"] == "REEMBED_FROM_SECTIONS"
        plan_path = tmp_path / "cut_plan.json"
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        backup_manifest = _make_valid_backup_manifest(tmp_path)

        # (a) Crash after stage: v1 remains sole active serving version, v2 hidden!
        res_stage = upgrade_mod.apply_plan(_base_ns(
            apply=True, plan_file=str(plan_path), backup_manifest=str(backup_manifest),
            confirm_env=TEST_PG_DB, run_id="cut-stage-crash", doc_ids=d_cut,
            pilot=False, include_reembed=True, max_docs=1, max_embed_chunks=5, max_model_calls=2, max_point_writes=10,
            embedding_endpoint=emb_url, simulate_crash_after_stage=True,
        ))
        assert res_stage["failed"] == 1
        pts_a = upgrade_mod._scroll_all_doc_points(qclient, TEST_QDRANT_COL, d_cut)
        active_a = [int(p.payload["index_version"]) for p in pts_a if p.payload.get("is_active_version") is not False]
        staged_a = [int(p.payload["index_version"]) for p in pts_a if p.payload.get("is_active_version") is False]
        assert active_a == [1]
        assert staged_a == [2]
        with psycopg.connect(TEST_PG_DSN, row_factory=dict_row) as conn:
            row_a = conn.execute("SELECT active_index_version, pending_index_version FROM documents.documents WHERE id::text=%s", (d_cut,)).fetchone()
            assert row_a["active_index_version"] == 1
            assert row_a["pending_index_version"] is None

        # (b) --resume MUST carry forward prior checkpoint evidence.spent (1 model_call + 1 doc used in (a))!
        calls_before = embed_calls["count"]
        res_resume = upgrade_mod.apply_plan(_base_ns(
            apply=True, resume=True, plan_file=str(plan_path), backup_manifest=str(backup_manifest),
            confirm_env=TEST_PG_DB, run_id="cut-stage-crash", doc_ids=d_cut,
            pilot=False, include_reembed=True, max_docs=1, max_embed_chunks=5, max_model_calls=1, max_point_writes=10,
            embedding_endpoint=emb_url,
        ))
        assert res_resume["spent"]["model_calls"] >= 1
        assert res_resume["skipped"] == 1
        assert embed_calls["count"] == calls_before

        # Fresh run with max_model_calls=0 on a doc lacking matching vectors MUST fail BEFORE calling embed HTTP!
        d_bud = str(uuid.uuid4())
        with psycopg.connect(TEST_PG_DSN, autocommit=True) as conn:
            _seed_doc(
                conn, qclient, mclient,
                doc_id=d_bud, code="801/QĐ-BUD", title="Thử chặn ngân sách model_calls",
                sections=[("Trang 1 · Mục 1", "Điều 1. Nội dung", "Nội dung cần embed mới hoàn toàn.")],
                embedding_provider="old-prov", embedding_model="old-model",
            )
        plan_bud = upgrade_mod.collect_inventory(_base_ns(report_dir=tmp_path))
        plan_bud_path = tmp_path / "bud_plan.json"
        plan_bud_path.write_text(json.dumps(plan_bud, ensure_ascii=False, indent=2), encoding="utf-8")
        calls_before_bud = embed_calls["count"]
        res_budget = upgrade_mod.apply_plan(_base_ns(
            apply=True, plan_file=str(plan_bud_path), backup_manifest=str(backup_manifest),
            confirm_env=TEST_PG_DB, run_id="cut-budget-zero", doc_ids=d_bud,
            pilot=False, include_reembed=True, max_docs=1, max_embed_chunks=5, max_model_calls=0, max_point_writes=10,
            embedding_endpoint=emb_url,
        ))
        assert res_budget["failed"] == 1
        assert "max-model-calls" in res_budget["details"][0]["error"]
        assert embed_calls["count"] == calls_before_bud

        # (c) Crash after Qdrant activate before DB commit -> compensating rollback restores v1!
        # The corpus now includes d_bud, so use the plan covering both IDs.
        res_act = upgrade_mod.apply_plan(_base_ns(
            apply=True, plan_file=str(plan_bud_path), backup_manifest=str(backup_manifest),
            confirm_env=TEST_PG_DB, run_id="cut-activate-crash", doc_ids=d_cut,
            pilot=False, include_reembed=True, max_docs=1, max_embed_chunks=5, max_model_calls=2, max_point_writes=10,
            embedding_endpoint=emb_url, simulate_crash_after_activate=True,
        ))
        assert res_act["failed"] == 1
        pts_c = upgrade_mod._scroll_all_doc_points(qclient, TEST_QDRANT_COL, d_cut)
        assert [int(p.payload["index_version"]) for p in pts_c if p.payload.get("is_active_version") is not False] == [1]
        assert [int(p.payload["index_version"]) for p in pts_c if p.payload.get("is_active_version") is False] == [2]
        with psycopg.connect(TEST_PG_DSN, row_factory=dict_row) as conn:
            row_c = conn.execute("SELECT active_index_version, pending_index_version FROM documents.documents WHERE id::text=%s", (d_cut,)).fetchone()
            assert row_c["active_index_version"] == 1
            assert row_c["pending_index_version"] is None

        # (d) Mid-cutover pending_index_version=2 fence in DocumentService.verify_evidence!
        with psycopg.connect(TEST_PG_DSN, autocommit=True) as conn:
            conn.execute("UPDATE documents.documents SET pending_index_version = 2 WHERE id::text = %s", (d_cut,))
        pool = ConnectionPool(conninfo=TEST_PG_DSN, min_size=1, max_size=2, kwargs={"row_factory": dict_row})
        try:
            with _mount_doc_service():
                doc_repo_mod = importlib.import_module("app.repositories.document_repository")
                doc_svc_mod = importlib.import_module("app.services.document_service")
                doc_sch_mod = importlib.import_module("app.schemas.document")
                svc = doc_svc_mod.DocumentService(doc_repo_mod.DocumentRepository(pool))
                v_resp = svc.verify_evidence(
                    doc_sch_mod.VerifyEvidenceRequest(
                        user_role="ADMIN",
                        as_of_date=date(2026, 12, 31).isoformat(),
                        candidates=[
                            {
                                "document_id": d_cut, "section_id": f"{d_cut}-sec-1",
                                "document_version": 1, "index_version": 2,
                                "source_kind": "EXTRACTED_TEXT", "location": "Trang 1",
                                "heading": "Điều 1", "content": "Nội dung v2 chưa chốt.",
                            },
                            {
                                "document_id": d_cut, "section_id": f"{d_cut}-sec-1",
                                "document_version": 1, "index_version": 1,
                                "source_kind": "EXTRACTED_TEXT", "location": "Trang 1",
                                "heading": "Điều 1", "content": "Nội dung gốc để đổi chỉ mục an toàn.",
                            },
                        ],
                    )
                )
                assert any(dr["reason"] == "INDEX_CUTOVER_IN_PROGRESS" for dr in v_resp.dropped)
                assert len(v_resp.verified_chunks) == 1
                assert v_resp.verified_chunks[0]["content"] == "Nội dung gốc để đổi chỉ mục an toàn."
        finally:
            pool.close()

        # (e) Concurrent revoke before cutover blocks prepare_index_cutover!
        with psycopg.connect(TEST_PG_DSN, autocommit=True) as conn:
            conn.execute("UPDATE documents.documents SET pending_index_version = NULL, workflow_status = 'REVOKED' WHERE id::text = %s", (d_cut,))
        pool2 = ConnectionPool(conninfo=TEST_PG_DSN, min_size=1, max_size=2, kwargs={"row_factory": dict_row})
        try:
            with _mount_doc_service():
                doc_repo_mod = importlib.import_module("app.repositories.document_repository")
                repo2 = doc_repo_mod.DocumentRepository(pool2)
                assert repo2.prepare_index_cutover(d_cut, expected_version=1, pending_index_version=2) is None
        finally:
            pool2.close()
    finally:
        srv.shutdown()
        srv.server_close()
