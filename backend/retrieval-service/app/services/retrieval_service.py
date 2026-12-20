import re
import unicodedata
import uuid
from fastapi import HTTPException, status
from qdrant_client import QdrantClient, models

from app.core.config import get_settings
from app.schemas.retrieval import (
    IndexDocumentRequest,
    IndexDocumentResponse,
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


def _normalize_ascii_upper(value: str) -> str:
    replaced = (value or "").replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", stripped).strip().upper()


def department_to_scope(department: str) -> str | None:
    norm = _normalize_ascii_upper(department)
    if not norm:
        return None
    if "DAO TAO" in norm or norm == "PHONG_DAO_TAO":
        return "PHONG_DAO_TAO"
    if "HSSV" in norm or "CONG TAC" in norm or "SINH VIEN" in norm or norm == "PHONG_CT_HSSV":
        return "PHONG_CT_HSSV"
    if "KH-TC" in norm or "KH_TC" in norm or "TAI CHINH" in norm or "KE HOACH" in norm or norm == "PHONG_KH_TC":
        return "PHONG_KH_TC"
    if "KHOA" in norm or "VIEN" in norm or norm == "KHOA_VIEN":
        return "KHOA_VIEN"
    return None


def compute_allowed_scopes(user_role: str, user_department: str) -> list[str]:
    role = (user_role or "").upper()
    if role == "ADMIN":
        return list(ALL_ADMIN_SCOPES)
    if role == "KNOWLEDGE_MANAGER":
        return list(MANAGER_SCOPES)
    scopes = ["ALL"]
    dept_scope = department_to_scope(user_department)
    if dept_scope and dept_scope not in scopes:
        scopes.append(dept_scope)
    return scopes


def deterministic_point_id(document_id: str, chunk_index: int) -> str:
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
            self.client.create_payload_index(
                collection_name=self.collection_name,
                field_name="document_id",
                field_schema=models.PayloadSchemaType.KEYWORD,
            )
            self.client.create_payload_index(
                collection_name=self.collection_name,
                field_name="access_scope",
                field_schema=models.PayloadSchemaType.KEYWORD,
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

    def index_document(self, payload: IndexDocumentRequest) -> IndexDocumentResponse:
        vector_size = len(payload.chunks[0].vector)
        self.ensure_collection(vector_size)

        # Idempotent replace: remove old vectors for document_id before upsert
        self.delete_document_vectors(payload.document_id)

        points = [
            models.PointStruct(
                id=deterministic_point_id(payload.document_id, chunk.chunk_index),
                vector=chunk.vector,
                payload={
                    "document_id": payload.document_id,
                    "doc_title": payload.title,
                    "category": payload.category,
                    "access_scope": payload.access_scope,
                    "section_id": chunk.section_id,
                    "chunk_index": chunk.chunk_index,
                    "location": chunk.location,
                    "heading": chunk.heading,
                    "content": chunk.content,
                },
            )
            for chunk in payload.chunks
        ]
        self.client.upsert(collection_name=self.collection_name, points=points, wait=True)

        return IndexDocumentResponse(
            document_id=payload.document_id,
            indexed_chunks=len(points),
            collection=self.collection_name,
        )

    def search(self, payload: SearchRequest) -> SearchResponse:
        allowed_scopes = compute_allowed_scopes(payload.user_role, payload.user_department)
        if not self.client.collection_exists(self.collection_name):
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

        qdrant_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="access_scope",
                    match=models.MatchAny(any=allowed_scopes),
                )
            ]
        )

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
            results.append(
                SearchResultItem(
                    document_id=str(p.get("document_id", "")),
                    doc_title=str(p.get("doc_title", "")),
                    category=str(p.get("category", "")),
                    access_scope=str(p.get("access_scope", "ALL")),
                    location=str(p.get("location", "")),
                    heading=str(p.get("heading", "")),
                    content=str(p.get("content", "")),
                    score=float(point.score),
                )
            )

        return SearchResponse(results=results, allowed_scopes=allowed_scopes)


def build_repository() -> RetrievalRepository:
    settings = get_settings()
    client = QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port, timeout=15.0)
    return RetrievalRepository(client, settings.qdrant_collection)
