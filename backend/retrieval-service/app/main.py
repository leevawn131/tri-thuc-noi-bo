from fastapi import Depends, FastAPI, Header, HTTPException, status

from app.core.config import get_settings
from app.schemas.retrieval import (
    ActivateVersionRequest,
    DocumentPointsResponse,
    IndexDocumentRequest,
    IndexDocumentResponse,
    PayloadUpdateRequest,
    PayloadUpdateResponse,
    SearchRequest,
    SearchResponse,
)
from app.services.retrieval_service import RetrievalRepository, build_repository

app = FastAPI(title="KnowDesk AI — Retrieval Service", version="1.0.0")


def verify_internal_token(x_internal_token: str | None = Header(default=None)) -> None:
    if x_internal_token != get_settings().internal_service_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid internal token")


@app.get("/health", tags=["health"])
def health(repo: RetrievalRepository = Depends(build_repository)):
    try:
        info = repo.health()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Qdrant unavailable: {exc}",
        )
    return {"status": "ok", "service": "retrieval-service", **info}


@app.post(
    "/internal/index",
    response_model=IndexDocumentResponse,
    dependencies=[Depends(verify_internal_token)],
)
def index_document(
    payload: IndexDocumentRequest,
    repo: RetrievalRepository = Depends(build_repository),
):
    return repo.index_document(payload)


@app.get(
    "/internal/documents/{document_id}/points",
    response_model=DocumentPointsResponse,
    dependencies=[Depends(verify_internal_token)],
)
def get_document_points(
    document_id: str,
    with_vectors: bool = False,
    repo: RetrievalRepository = Depends(build_repository),
):
    return repo.list_document_points(document_id, with_vectors=with_vectors)


@app.post(
    "/internal/documents/{document_id}/payload",
    response_model=PayloadUpdateResponse,
    dependencies=[Depends(verify_internal_token)],
)
def update_document_payload(
    document_id: str,
    payload: PayloadUpdateRequest,
    repo: RetrievalRepository = Depends(build_repository),
):
    return repo.update_document_payload(document_id, payload)


@app.post(
    "/internal/documents/{document_id}/activate-version",
    dependencies=[Depends(verify_internal_token)],
)
def activate_document_version(
    document_id: str,
    payload: ActivateVersionRequest,
    repo: RetrievalRepository = Depends(build_repository),
):
    return repo.activate_version(document_id, payload.index_version)


@app.delete(
    "/internal/documents/{document_id}",
    dependencies=[Depends(verify_internal_token)],
)
def delete_document_vectors(
    document_id: str,
    repo: RetrievalRepository = Depends(build_repository),
):
    repo.delete_document_vectors(document_id)
    return {"deleted": True, "document_id": document_id}


@app.post(
    "/internal/search",
    response_model=SearchResponse,
    dependencies=[Depends(verify_internal_token)],
)
def search(
    payload: SearchRequest,
    repo: RetrievalRepository = Depends(build_repository),
):
    return repo.search(payload)
