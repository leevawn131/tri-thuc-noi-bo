from urllib.parse import quote
from fastapi import APIRouter, Body, Depends, File, Form, Response, UploadFile

from app.api.dependencies import get_current_user, get_document_service, verify_internal_token
from app.schemas.document import (
    CheckAccessRequest,
    CheckAccessResponse,
    ClearPendingCutoverRequest,
    CreateRelationRequest,
    DocumentExcerptResponse,
    DocumentRelationsResponse,
    DocumentResponse,
    DocumentRevisionDTO,
    DocumentStatsResponse,
    InternalDocumentInfo,
    LexicalSearchRequest,
    LexicalSearchResponse,
    PrepareIndexCutoverRequest,
    ProcessingResultUpdate,
    ReprocessDocumentRequest,
    ResolveEffectiveRequest,
    StructureNodeDTO,
    UpdateDocumentRequest,
    UpdateRelationRequest,
    VerifyEvidenceRequest,
    VerifyEvidenceResponse,
    WorkflowActionRequest,
)
from app.services.document_service import AuthUser, DocumentService

router = APIRouter(tags=["documents"])


@router.get("/api/documents", response_model=list[DocumentResponse])
def list_documents(
    search: str | None = None,
    category: str | None = None,
    document_type: str | None = None,
    validity_status: str | None = None,
    status: str | None = None,
    review_status: str | None = None,
    workflow_status: str | None = None,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return service.list_documents(
        current_user,
        search=search,
        category=category,
        document_type=document_type,
        validity_status=validity_status,
        doc_status=status,
        review_status=review_status,
        workflow_status=workflow_status,
    )


@router.get("/api/documents/{doc_id}", response_model=DocumentResponse)
def get_document(
    doc_id: str,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return service.get_document_detail(doc_id, current_user)


@router.get("/api/documents/{doc_id}/excerpt", response_model=DocumentExcerptResponse)
def get_document_excerpt(
    doc_id: str,
    section_id: str | None = None,
    location: str | None = None,
    content_hash: str | None = None,
    expected_version: int | None = None,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return service.get_document_excerpt(
        doc_id,
        current_user,
        section_id=section_id,
        location=location,
        content_hash=content_hash,
        expected_version=expected_version,
    )


@router.get("/api/documents/{doc_id}/structure", response_model=list[StructureNodeDTO])
def get_document_structure(
    doc_id: str,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return service.get_structure_nodes(doc_id, current_user)


@router.get("/api/documents/{doc_id}/relations", response_model=DocumentRelationsResponse)
def get_document_relations(
    doc_id: str,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return service.get_relations(doc_id, current_user)


@router.post("/api/documents/{doc_id}/relations", status_code=201)
def create_document_relation(
    doc_id: str,
    payload: CreateRelationRequest,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return service.create_relation(doc_id, current_user, payload)


@router.patch("/api/documents/{doc_id}/relations/{rel_id}")
def update_document_relation(
    doc_id: str,
    rel_id: str,
    payload: UpdateRelationRequest,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return service.update_relation(doc_id, rel_id, current_user, payload)


@router.get("/api/documents/{doc_id}/revisions", response_model=list[DocumentRevisionDTO])
def get_document_revisions(
    doc_id: str,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return service.get_revisions(doc_id, current_user)


@router.post("/api/documents/upload", response_model=DocumentResponse, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(""),
    category: str = Form(""),
    document_type: str = Form(""),
    document_code: str = Form(""),
    summary: str = Form(""),
    issuing_body: str = Form(""),
    issued_date: str = Form(""),
    effective_from: str = Form(""),
    effective_to: str = Form(""),
    validity_note: str = Form(""),
    signer: str = Form(""),
    recipients: str = Form(""),
    access_scope: str = Form("ALL"),
    needs_ocr: bool = Form(False),
    workflow_status: str = Form("PUBLISHED"),
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return await service.upload_document(
        current_user,
        file=file,
        title=title,
        category=category,
        document_type=document_type,
        document_code=document_code,
        summary=summary,
        issuing_body=issuing_body,
        issued_date=issued_date,
        effective_from=effective_from,
        effective_to=effective_to,
        validity_note=validity_note,
        signer=signer,
        recipients=recipients,
        access_scope=access_scope,
        needs_ocr=needs_ocr,
        workflow_status=workflow_status,
    )


@router.put("/api/documents/{doc_id}", response_model=DocumentResponse)
async def update_document(
    doc_id: str,
    payload: UpdateDocumentRequest,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return await service.update_document(doc_id, current_user, payload)


@router.post("/api/documents/{doc_id}/workflow", response_model=DocumentResponse)
async def update_document_workflow(
    doc_id: str,
    payload: WorkflowActionRequest,
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    return await service.apply_workflow_action(doc_id, current_user, payload)


@router.post("/api/documents/{doc_id}/reprocess", response_model=DocumentResponse)
async def reprocess_document(
    doc_id: str,
    force_ocr: bool = False,
    payload: ReprocessDocumentRequest | None = Body(default=None),
    current_user: AuthUser = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
):
    effective_mode = payload.mode if payload else "full"
    effective_force_ocr = force_ocr or (payload.forceOcr if payload else False)
    effective_override = payload.overrideManual if payload else False
    effective_pages = payload.targetPages if payload else None
    return await service.reprocess_document(
        doc_id,
        current_user,
        mode=effective_mode,
        force_ocr=effective_force_ocr,
        override_manual=effective_override,
        target_pages=effective_pages,
    )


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
    encoded_name = quote(filename)
    return Response(
        content=data,
        media_type=mime_type,
        headers={
            "X-Original-Filename": encoded_name,
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}",
            "X-Content-Type-Options": "nosniff",
        },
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
    "/internal/documents/verify-evidence",
    response_model=VerifyEvidenceResponse,
    dependencies=[Depends(verify_internal_token)],
)
def verify_evidence(
    payload: VerifyEvidenceRequest,
    service: DocumentService = Depends(get_document_service),
):
    return service.verify_evidence(payload)


@router.post(
    "/internal/documents/search-lexical",
    response_model=LexicalSearchResponse,
    dependencies=[Depends(verify_internal_token)],
)
def search_lexical(
    payload: LexicalSearchRequest,
    service: DocumentService = Depends(get_document_service),
):
    return service.search_lexical(payload)


@router.post(
    "/internal/documents/resolve-effective",
    dependencies=[Depends(verify_internal_token)],
)
def resolve_effective(
    payload: ResolveEffectiveRequest,
    service: DocumentService = Depends(get_document_service),
):
    return service.resolve_effective(payload)


@router.post(
    "/internal/documents/check-access",
    response_model=CheckAccessResponse,
    dependencies=[Depends(verify_internal_token)],
)
def check_access(
    payload: CheckAccessRequest,
    service: DocumentService = Depends(get_document_service),
):
    return service.check_access(payload)


@router.post(
    "/internal/documents/{doc_id}/prepare-index-cutover",
    dependencies=[Depends(verify_internal_token)],
)
def prepare_index_cutover(
    doc_id: str,
    payload: PrepareIndexCutoverRequest,
    service: DocumentService = Depends(get_document_service),
):
    return service.prepare_index_cutover(doc_id, payload)


@router.post(
    "/internal/documents/{doc_id}/clear-pending-cutover",
    dependencies=[Depends(verify_internal_token)],
)
def clear_pending_cutover(
    doc_id: str,
    payload: ClearPendingCutoverRequest,
    service: DocumentService = Depends(get_document_service),
):
    return service.clear_pending_cutover(doc_id, payload)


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
