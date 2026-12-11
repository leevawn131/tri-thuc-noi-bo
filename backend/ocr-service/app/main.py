from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile, status

from app.core.config import get_settings
from app.schemas.ocr import OcrExtractResponse
from app.services.ocr_service import _parse_page_numbers, check_tesseract_available, extract_text_with_ocr

app = FastAPI(title="KnowDesk AI — OCR Service", version="1.0.0")


def verify_internal_token(x_internal_token: str | None = Header(default=None)) -> None:
    if x_internal_token != get_settings().internal_service_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid internal token")


@app.get("/health", tags=["health"])
def health():
    try:
        has_langs, langs = check_tesseract_available()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Tesseract unavailable: {exc}",
        )
    if not has_langs:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Missing vie/eng OCR languages. Available: {langs}",
        )
    return {"status": "ok", "service": "ocr-service", "languages": ["vie", "eng"]}


@app.post(
    "/internal/ocr/extract",
    response_model=OcrExtractResponse,
    dependencies=[Depends(verify_internal_token)],
)
async def ocr_extract(
    file: UploadFile = File(...),
    pages: str | None = Form(default=None),
):
    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tệp trống.")
    try:
        page_numbers = _parse_page_numbers(pages)
        return extract_text_with_ocr(
            file_bytes,
            file.filename or "upload.png",
            file.content_type,
            page_numbers=page_numbers,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi xử lý OCR: {exc}",
        )
