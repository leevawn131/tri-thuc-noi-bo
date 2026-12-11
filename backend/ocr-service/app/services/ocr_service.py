from io import BytesIO
from pathlib import Path
from PIL import Image, ImageOps
from pdf2image import convert_from_bytes
import pytesseract

from app.core.config import get_settings
from app.schemas.ocr import OcrExtractResponse, OcrPage

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def preprocess_image(image: Image.Image) -> Image.Image:
    grayscale = ImageOps.grayscale(image)
    return ImageOps.autocontrast(grayscale)


def check_tesseract_available() -> tuple[bool, list[str]]:
    langs = pytesseract.get_languages(config="")
    return ("vie" in langs and "eng" in langs, langs)


def extract_text_with_ocr(file_bytes: bytes, filename: str, content_type: str | None = None) -> OcrExtractResponse:
    settings = get_settings()
    ext = Path(filename or "").suffix.lower()
    is_pdf = ext == ".pdf" or (content_type or "").lower() == "application/pdf"

    if is_pdf:
        images = convert_from_bytes(file_bytes, dpi=settings.pdf_dpi)
    elif ext in IMAGE_EXTENSIONS or (content_type or "").lower().startswith("image/"):
        images = [Image.open(BytesIO(file_bytes))]
    else:
        raise ValueError(f"Định dạng tệp không hỗ trợ OCR: {filename}")

    pages: list[OcrPage] = []
    for idx, img in enumerate(images, start=1):
        processed = preprocess_image(img)
        text = pytesseract.image_to_string(processed, lang=settings.ocr_languages)
        pages.append(OcrPage(page_number=idx, text=text.strip()))

    return OcrExtractResponse(
        pages=pages,
        total_pages=len(pages),
        engine=f"tesseract-{settings.ocr_languages}",
    )
