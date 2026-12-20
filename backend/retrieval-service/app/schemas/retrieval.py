from typing import Literal
from pydantic import BaseModel, Field


AccessScope = Literal[
    "ALL",
    "PHONG_DAO_TAO",
    "PHONG_CT_HSSV",
    "PHONG_KH_TC",
    "KHOA_VIEN",
    "ADMIN_ONLY",
]


class ChunkVectorItem(BaseModel):
    section_id: str | None = None
    chunk_index: int = Field(ge=0)
    location: str
    heading: str
    content: str
    vector: list[float] = Field(min_length=1)


class IndexDocumentRequest(BaseModel):
    document_id: str
    title: str
    category: str
    access_scope: AccessScope = "ALL"
    chunks: list[ChunkVectorItem] = Field(min_length=1)


class IndexDocumentResponse(BaseModel):
    document_id: str
    indexed_chunks: int
    collection: str


class SearchRequest(BaseModel):
    query_vector: list[float] = Field(min_length=1)
    user_role: str
    user_department: str = ""
    top_k: int = Field(default=5, ge=1, le=20)
    score_threshold: float = Field(default=0.32, ge=0.0, le=1.0)


class SearchResultItem(BaseModel):
    document_id: str
    doc_title: str
    category: str
    access_scope: str
    location: str
    heading: str
    content: str
    score: float


class SearchResponse(BaseModel):
    results: list[SearchResultItem]
    allowed_scopes: list[str]
