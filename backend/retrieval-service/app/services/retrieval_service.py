import re
import unicodedata
import uuid
from typing import Any
from fastapi import HTTPException, status
from qdrant_client import QdrantClient, models

from app.core.config import get_settings
from app.schemas.retrieval import (
    DocumentPointsResponse,
    IndexDocumentRequest,
    IndexDocumentResponse,
    PayloadUpdateRequest,
    PayloadUpdateResponse,
    SearchRequest,
    SearchResponse,
    SearchResultItem,
)

ALL_ADMIN_SCOPES: tuple[str, ...] = (
    "ALL",
    "PHONG_DAO_TAO",
    "PHONG_CT_HSSV",
    "PHONG_KH_TC",
    "KHOA_VIEN",
    "ADMIN_ONLY",
)
MANAGER_SCOPES: tuple[str, ...] = (
    "ALL",
    "PHONG_DAO_TAO",
    "PHONG_CT_HSSV",
    "PHONG_KH_TC",
    "KHOA_VIEN",
)
DEPARTMENT_CODE_TO_SCOPE: dict[str, str | None] = {
    "BAN_GIAM_HIEU": "ADMIN_ONLY",
    "PHONG_DAO_TAO": "PHONG_DAO_TAO",
    "PHONG_CT_HSSV": "PHONG_CT_HSSV",
    "PHONG_KH_TC": "PHONG_KH_TC",
    "KHOA_VIEN": "KHOA_VIEN",
    "PHONG_HC_TH": None,
    "LEGACY_CSKH": None,  # Ambiguous legacy scope — never silently grant department access!
}
PRIMARY_SOURCE_KINDS: tuple[str, ...] = (
    "EXTRACTED_TEXT",
    "OCR_TEXT",
    "HUMAN_APPROVED",
    "TABLE_ROW",
)


def _normalize_ascii_upper(value: str) -> str:
    replaced = (value or "").replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", stripped).strip().upper()


def department_to_scope(department: str, department_code: str = "") -> str | None:
    code = (department_code or "").strip().upper()
    if code and code in DEPARTMENT_CODE_TO_SCOPE:
        return DEPARTMENT_CODE_TO_SCOPE[code]
    norm = _normalize_ascii_upper(department)
    if not norm:
        return None
    if norm in DEPARTMENT_CODE_TO_SCOPE:
        return DEPARTMENT_CODE_TO_SCOPE[norm]
    if "DAO TAO" in norm:
        return "PHONG_DAO_TAO"
    if "HSSV" in norm or "CONG TAC" in norm or "SINH VIEN" in norm:
        return "PHONG_CT_HSSV"
    if "KH-TC" in norm or "KH_TC" in norm or "TAI CHINH" in norm or "KE HOACH" in norm:
        return "PHONG_KH_TC"
    if "KHOA" in norm or "VIEN" in norm:
        return "KHOA_VIEN"
    return None


def compute_allowed_scopes(
    user_role: str,
    user_department: str = "",
    user_department_code: str = "",
) -> list[str]:
    role = (user_role or "").upper()
    if role == "ADMIN":
        return list(ALL_ADMIN_SCOPES)
    if role == "KNOWLEDGE_MANAGER":
        return list(MANAGER_SCOPES)
    scopes = ["ALL"]
    dept_scope = department_to_scope(user_department, user_department_code)
    if dept_scope and dept_scope not in scopes:
        scopes.append(dept_scope)
    return scopes


def deterministic_point_id(
    document_id: str,
    chunk_index: int,
    *,
    index_version: int | None = None,
    chunk_id: str | None = None,
) -> str:
    if index_version is not None and chunk_id:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"knowdesk:{document_id}:v{index_version}:{chunk_id}"))
    if index_version is not None:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"knowdesk:{document_id}:v{index_version}:{chunk_index}"))
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"knowdesk:{document_id}:{chunk_index}"))


class RetrievalRepository:
    def __init__(self, client: QdrantClient, collection_name: str):
        self.client = client
        self.collection_name = collection_name

    def health(self) -> dict:
        collections = self.client.get_collections()
        exists = any(c.name == self.collection_name for c in collections.collections)
        return {"collection": self.collection_name, "collection_exists": exists}

    def ensure_collection(self, vector_size: int) -> None:
        if not self.client.collection_exists(self.collection_name):
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(
                    size=vector_size,
                    distance=models.Distance.COSINE,
                ),
            )
            for field_name, field_schema in (
                ("document_id", models.PayloadSchemaType.KEYWORD),
                ("access_scope", models.PayloadSchemaType.KEYWORD),
                ("source_kind", models.PayloadSchemaType.KEYWORD),
                ("workflow_status", models.PayloadSchemaType.KEYWORD),
                ("index_version", models.PayloadSchemaType.INTEGER),
            ):
                self.client.create_payload_index(
                    collection_name=self.collection_name,
                    field_name=field_name,
                    field_schema=field_schema,
                )
            return

        info = self.client.get_collection(self.collection_name)
        vectors_cfg = info.config.params.vectors
        existing_size = getattr(vectors_cfg, "size", None)
        if existing_size is not None and existing_size != vector_size:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Vector dimension mismatch: Qdrant collection '{self.collection_name}' expects "
                    f"{existing_size} dims, received {vector_size}."
                ),
            )

    def list_document_points(
        self,
        document_id: str,
        *,
        with_vectors: bool = False,
    ) -> DocumentPointsResponse:
        if not self.client.collection_exists(self.collection_name):
            return DocumentPointsResponse(document_id=document_id, points=[])

        collected: list[dict[str, Any]] = []
        offset = None
        doc_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="document_id",
                    match=models.MatchValue(value=document_id),
                )
            ]
        )
        while True:
            records, offset = self.client.scroll(
                collection_name=self.collection_name,
                scroll_filter=doc_filter,
                limit=200,
                offset=offset,
                with_payload=True,
                with_vectors=with_vectors,
            )
            for rec in records:
                entry: dict[str, Any] = {
                    "id": str(rec.id),
                    "payload": dict(rec.payload or {}),
                }
                if with_vectors:
                    entry["vector"] = list(rec.vector) if isinstance(rec.vector, (list, tuple)) else rec.vector
                collected.append(entry)
            if offset is None:
                break
        return DocumentPointsResponse(document_id=document_id, points=collected)

    def delete_document_vectors(self, document_id: str) -> None:
        if not self.client.collection_exists(self.collection_name):
            return
        self.client.delete(
            collection_name=self.collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="document_id",
                            match=models.MatchValue(value=document_id),
                        )
                    ]
                )
            ),
            wait=True,
        )

    def _delete_other_versions(self, document_id: str, keep_index_version: int) -> None:
        """Delete ONLY obsolete points after new version upsert & count verification succeed."""
        existing = self.list_document_points(document_id, with_vectors=False).points
        obsolete_ids = [
            pt["id"]
            for pt in existing
            if int((pt.get("payload") or {}).get("index_version") or 0) != keep_index_version
        ]
        if obsolete_ids:
            self.client.delete(
                collection_name=self.collection_name,
                points_selector=models.PointIdsList(points=obsolete_ids),
                wait=True,
            )

    def index_document(self, payload: IndexDocumentRequest) -> IndexDocumentResponse:
        vector_size = len(payload.chunks[0].vector)
        self.ensure_collection(vector_size)

        # Safe versioned replacement:
        # 1. Upsert NEW version points alongside old points (never delete-before-upsert!).
        # 2. Verify every new point is persisted.
        # 3. Only THEN remove obsolete points from prior index versions.
        new_version = payload.index_version
        initial_active = not bool(payload.stage_only)
        points = [
            models.PointStruct(
                id=deterministic_point_id(
                    payload.document_id,
                    chunk.chunk_index,
                    index_version=new_version,
                    chunk_id=chunk.chunk_id,
                ),
                vector=chunk.vector,
                payload={
                    "document_id": payload.document_id,
                    "doc_title": payload.title,
                    "category": payload.category,
                    "access_scope": payload.access_scope,
                    "document_version": payload.document_version,
                    "index_version": new_version,
                    "is_active_version": initial_active,
                    "workflow_status": payload.workflow_status,
                    "review_status": payload.review_status,
                    "document_code": payload.document_code,
                    "issued_date": payload.issued_date,
                    "effective_from": payload.effective_from,
                    "effective_to": payload.effective_to,
                    "validity_mode": payload.validity_mode,
                    "chunk_id": chunk.chunk_id or f"{payload.document_id}:v{new_version}:c{chunk.chunk_index}",
                    "chunk_hash": chunk.chunk_hash,
                    "section_id": chunk.section_id,
                    "stable_section_id": chunk.stable_section_id or chunk.section_id,
                    "source_kind": chunk.source_kind,
                    "chunk_index": chunk.chunk_index,
                    "location": chunk.location,
                    "heading": chunk.heading,
                    "content": chunk.content,
                    "page_number": chunk.page_number,
                    "sheet_name": chunk.sheet_name,
                    "row_start": chunk.row_start,
                    "row_end": chunk.row_end,
                    "embedding_provider": payload.embedding_provider,
                    "embedding_model": payload.embedding_model,
                },
            )
            for chunk in payload.chunks
        ]
        for start in range(0, len(points), 250):
            self.client.upsert(
                collection_name=self.collection_name,
                points=points[start : start + 250],
                wait=True,
            )

        # Verify persisted count & mandatory payload fields for the new version before retiring or activating
        after_points = self.list_document_points(payload.document_id, with_vectors=False).points
        new_ver_points = [
            pt
            for pt in after_points
            if int((pt.get("payload") or {}).get("index_version") or 0) == new_version
        ]
        if len(new_ver_points) != len(points):
            raise RuntimeError(
                f"Versioned index verification failed for {payload.document_id}: expected {len(points)} v{new_version} points, found {len(new_ver_points)}."
            )
        required_fields = ("document_id", "access_scope", "workflow_status", "source_kind", "location", "content")
        for pt in new_ver_points:
            pl = pt.get("payload") or {}
            missing = [f for f in required_fields if not pl.get(f)]
            if missing:
                raise RuntimeError(
                    f"Versioned index payload check failed for {payload.document_id}: point {pt.get('id')} missing {missing}."
                )

        # NEVER delete previous versions during staged cutover or explicit retention!
        if not payload.stage_only and not payload.retain_previous_versions:
            self._delete_other_versions(payload.document_id, keep_index_version=new_version)

        return IndexDocumentResponse(
            document_id=payload.document_id,
            indexed_chunks=len(points),
            index_version=new_version,
            collection=self.collection_name,
            staged=bool(payload.stage_only),
            active_version_preserved=bool(payload.stage_only or payload.retain_previous_versions),
        )

    def update_document_payload(
        self,
        document_id: str,
        req: PayloadUpdateRequest,
    ) -> PayloadUpdateResponse:
        if not self.client.collection_exists(self.collection_name):
            return PayloadUpdateResponse(document_id=document_id, updated_points=0, previous_payloads=[])

        existing = self.list_document_points(document_id, with_vectors=False).points
        if req.index_version is not None:
            target_points = [
                pt
                for pt in existing
                if int((pt.get("payload") or {}).get("index_version") or 0) == req.index_version
            ]
        else:
            target_points = existing

        if not target_points:
            return PayloadUpdateResponse(document_id=document_id, updated_points=0, previous_payloads=[])

        prev_snapshots = [
            {
                "id": pt["id"],
                "payload": {k: (pt.get("payload") or {}).get(k) for k in req.payload.keys()},
            }
            for pt in target_points
        ]
        point_ids = [pt["id"] for pt in target_points]
        self.client.set_payload(
            collection_name=self.collection_name,
            payload=req.payload,
            points=point_ids,
            wait=True,
        )
        return PayloadUpdateResponse(
            document_id=document_id,
            updated_points=len(point_ids),
            previous_payloads=prev_snapshots,
        )

    def activate_version(self, document_id: str, target_index_version: int) -> dict[str, Any]:
        """Atomically switch serving version without ever activating all points by document_id.

        Treats legacy points missing index_version as version 1 so rollback to v1 works cleanly!
        """
        existing = self.list_document_points(document_id, with_vectors=False).points

        def _pt_version(pt: dict[str, Any]) -> int:
            raw = (pt.get("payload") or {}).get("index_version")
            try:
                return int(raw) if raw is not None else 1
            except (TypeError, ValueError):
                return 0

        activate_ids = [pt["id"] for pt in existing if _pt_version(pt) == target_index_version]
        if not activate_ids:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Không tìm thấy vector phiên bản v{target_index_version} cho tài liệu {document_id}.",
            )
        activate_set = set(activate_ids)
        deactivate_ids = [pt["id"] for pt in existing if pt["id"] not in activate_set]
        # Activate new version points ONLY, and deactivate all prior versions
        self.client.set_payload(
            collection_name=self.collection_name,
            payload={"is_active_version": True},
            points=activate_ids,
            wait=True,
        )
        if deactivate_ids:
            self.client.set_payload(
                collection_name=self.collection_name,
                payload={"is_active_version": False},
                points=deactivate_ids,
                wait=True,
            )
        return {
            "document_id": document_id,
            "active_index_version": target_index_version,
            "active_points": len(activate_ids),
            "deactivated_points": len(deactivate_ids),
        }

    def search(self, payload: SearchRequest) -> SearchResponse:
        if payload.allowed_scopes is not None:
            # Server-supplied canonical scopes are intersected/validated to avoid empty accidental open access
            allowed_scopes = [s for s in payload.allowed_scopes if s in set(ALL_ADMIN_SCOPES)]
        else:
            allowed_scopes = compute_allowed_scopes(
                payload.user_role,
                payload.user_department,
                payload.user_department_code,
            )
        if not allowed_scopes or not self.client.collection_exists(self.collection_name):
            return SearchResponse(results=[], allowed_scopes=allowed_scopes)

        info = self.client.get_collection(self.collection_name)
        existing_size = getattr(info.config.params.vectors, "size", None)
        if existing_size is not None and existing_size != len(payload.query_vector):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Vector dimension mismatch during search: collection expects {existing_size} "
                    f"dims, query has {len(payload.query_vector)}."
                ),
            )

        must_conditions: list[models.Condition] = [
            models.FieldCondition(
                key="access_scope",
                match=models.MatchAny(any=allowed_scopes),
            )
        ]
        must_not_conditions: list[models.Condition] = [
            models.FieldCondition(
                key="is_active_version",
                match=models.MatchValue(value=False),
            )
        ]
        if payload.exclude_workflow_statuses:
            must_not_conditions.append(
                models.FieldCondition(
                    key="workflow_status",
                    match=models.MatchAny(any=payload.exclude_workflow_statuses),
                )
            )
        if payload.source_kinds:
            if payload.include_legacy:
                # Allow matching explicit source_kinds OR legacy points missing source_kind field
                # (ai-qa-service / document-service will reconcile legacy points before trusting them!)
                must_conditions.append(
                    models.Filter(
                        should=[
                            models.FieldCondition(
                                key="source_kind",
                                match=models.MatchAny(any=payload.source_kinds),
                            ),
                            models.IsEmptyCondition(is_empty=models.PayloadField(key="source_kind")),
                        ]
                    )
                )
            else:
                must_conditions.append(
                    models.FieldCondition(
                        key="source_kind",
                        match=models.MatchAny(any=payload.source_kinds),
                    )
                )

        qdrant_filter = models.Filter(must=must_conditions, must_not=must_not_conditions)

        response = self.client.query_points(
            collection_name=self.collection_name,
            query=payload.query_vector,
            query_filter=qdrant_filter,
            limit=payload.top_k,
            score_threshold=payload.score_threshold,
            with_payload=True,
        )

        results: list[SearchResultItem] = []
        for point in response.points:
            p = point.payload or {}
            # Never silently treat missing source_kind on legacy points as primary evidence!
            raw_kind = p.get("source_kind")
            resolved_kind = str(raw_kind) if raw_kind else "LEGACY_UNKNOWN"
            results.append(
                SearchResultItem(
                    point_id=str(getattr(point, "id", "")),
                    document_id=str(p.get("document_id", "")),
                    doc_title=str(p.get("doc_title", "")),
                    category=str(p.get("category", "")),
                    access_scope=str(p.get("access_scope", "ALL")),
                    chunk_id=p.get("chunk_id"),
                    chunk_hash=p.get("chunk_hash"),
                    section_id=p.get("section_id"),
                    stable_section_id=p.get("stable_section_id"),
                    document_version=int(p.get("document_version") or 1),
                    index_version=int(p.get("index_version") or 1),
                    source_kind=resolved_kind,
                    workflow_status=str(p.get("workflow_status") or "PUBLISHED"),
                    review_status=str(p.get("review_status") or "LEGACY_UNVERIFIED"),
                    document_code=p.get("document_code"),
                    issued_date=p.get("issued_date"),
                    effective_from=p.get("effective_from"),
                    effective_to=p.get("effective_to"),
                    validity_mode=str(p.get("validity_mode") or "UNKNOWN"),
                    location=str(p.get("location", "")),
                    heading=str(p.get("heading", "")),
                    content=str(p.get("content", "")),
                    page_number=p.get("page_number"),
                    sheet_name=p.get("sheet_name"),
                    row_start=p.get("row_start"),
                    row_end=p.get("row_end"),
                    embedding_provider=p.get("embedding_provider"),
                    embedding_model=p.get("embedding_model"),
                    score=float(point.score),
                )
            )

        return SearchResponse(results=results, allowed_scopes=allowed_scopes)


def build_repository() -> RetrievalRepository:
    settings = get_settings()
    client = QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port, timeout=60.0)
    return RetrievalRepository(client, settings.qdrant_collection)
