from urllib.parse import quote
from fastapi import APIRouter, Body, Depends, File, Form, Response, UploadFile

from app.api.dependencies import get_current_user, get_document_service, verify_internal_token
from app.schemas.document import (
    DocumentResponse,
    DocumentStatsResponse,
    InternalDocumentInfo,
    ProcessingResultUpdate,
    ReprocessDocumentRequest,
    UpdateDocumentRequest,
)
from app.services.document_service import AuthUser, DocumentService

router = APIRouter(tags=["documents"])


@router.get("/api/documents", response_model=list[DocumentResponse])
def list_documents(
    search: str | None = None,
    category: str | None = None,
    status: str | None = None,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return service.list_documents(current_user, search=search, category=category, doc_status=status)


@router.get("/api/documents/{doc_id}", response_model=DocumentResponse)
def get_document(
    doc_id: str,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return service.get_document_detail(doc_id, current_user)


@router.post("/api/documents/upload", response_model=DocumentResponse, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(""),
    category: str = Form("Đổi trả & Hoàn tiền"),
    access_scope: str = Form("ALL"),
    needs_ocr: bool = Form(False),
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return await service.upload_document(
        current_user,
        file=file,
        title=title,
        category=category,
        access_scope=access_scope,
        needs_ocr=needs_ocr,
    )


@router.put("/api/documents/{doc_id}", response_model=DocumentResponse)
async def update_document(
    doc_id: str,
    payload: UpdateDocumentRequest,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return await service.update_document(doc_id, current_user, payload)


@router.post("/api/documents/{doc_id}/reprocess", response_model=DocumentResponse)
async def reprocess_document(
    doc_id: str,
    force_ocr: bool = False,
    payload: ReprocessDocumentRequest | None = Body(default=None),
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    effective_force_ocr = force_ocr or (payload.forceOcr if payload else False)
    return await service.reprocess_document(doc_id, current_user, force_ocr=effective_force_ocr)


@router.delete("/api/documents/{doc_id}")
async def delete_document(
    doc_id: str,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return await service.delete_document(doc_id, current_user)


@router.get(
    "/internal/documents/{doc_id}",
    response_model=InternalDocumentInfo,
    dependencies=[Depends(verify_internal_token)],
)
def get_internal_document(
    doc_id: str,
    service: DocumentService = Depends(get_document_service),
):
    return service.get_internal_document(doc_id)


@router.get(
    "/internal/documents/{doc_id}/download",
    dependencies=[Depends(verify_internal_token)],
)
def download_internal_file(
    doc_id: str,
    service: DocumentService = Depends(get_document_service),
):
    data, filename, mime_type = service.download_internal_file(doc_id)
    return Response(
        content=data,
        media_type=mime_type,
        headers={"X-Original-Filename": quote(filename)},
    )


@router.put(
    "/internal/documents/{doc_id}/processing-result",
    response_model=DocumentResponse,
    dependencies=[Depends(verify_internal_token)],
)
def update_processing_result(
    doc_id: str,
    payload: ProcessingResultUpdate,
    service: DocumentService = Depends(get_document_service),
):
    return service.apply_processing_result(doc_id, payload)


@router.post(
    "/internal/documents/{doc_id}/increment-citation",
    dependencies=[Depends(verify_internal_token)],
)
def increment_citation(
    doc_id: str,
    service: DocumentService = Depends(get_document_service),
):
    service.increment_citation(doc_id)
    return {"ok": True}


@router.get(
    "/internal/stats",
    response_model=DocumentStatsResponse,
    dependencies=[Depends(verify_internal_token)],
)
def get_stats(service: DocumentService = Depends(get_document_service)):
    return service.get_stats()
