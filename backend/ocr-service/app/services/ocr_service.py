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


def _parse_page_numbers(pages_spec: str | None) -> list[int] | None:
    if pages_spec is None or not pages_spec.strip():
        return None
    parsed: list[int] = []
    for raw_part in pages_spec.split(","):
        part = raw_part.strip()
        if not part:
            raise ValueError("Danh sách trang OCR không hợp lệ (ví dụ hợp lệ: '1,3,4').")
        try:
            page_num = int(part)
        except ValueError as exc:
            raise ValueError(f"Số trang OCR không hợp lệ: '{part}'.") from exc
        if page_num < 1:
            raise ValueError(f"Số trang OCR phải là số nguyên dương (>= 1), nhận: {page_num}.")
        parsed.append(page_num)
    return sorted(set(parsed))


def _group_contiguous_pages(page_numbers: list[int]) -> list[tuple[int, int]]:
    if not page_numbers:
        return []
    ordered = sorted(set(page_numbers))
    ranges: list[tuple[int, int]] = []
    start = ordered[0]
    end = ordered[0]
    for num in ordered[1:]:
        if num == end + 1:
            end = num
        else:
            ranges.append((start, end))
            start = num
            end = num
    ranges.append((start, end))
    return ranges


def extract_text_with_ocr(
    file_bytes: bytes,
    filename: str,
    content_type: str | None = None,
    page_numbers: list[int] | None = None,
) -> OcrExtractResponse:
    settings = get_settings()
    ext = Path(filename or "").suffix.lower()
    is_pdf = ext == ".pdf" or (content_type or "").lower() == "application/pdf"

    pages: list[OcrPage] = []
    if is_pdf:
        if page_numbers is None:
            images = convert_from_bytes(file_bytes, dpi=settings.pdf_dpi)
            for idx, img in enumerate(images, start=1):
                processed = preprocess_image(img)
                text = pytesseract.image_to_string(processed, lang=settings.ocr_languages)
                pages.append(OcrPage(page_number=idx, text=text.strip()))
        else:
            if not page_numbers or any(p < 1 for p in page_numbers):
                raise ValueError("Danh sách trang OCR không hợp lệ.")
            for start, end in _group_contiguous_pages(page_numbers):
                range_images = convert_from_bytes(
                    file_bytes,
                    dpi=settings.pdf_dpi,
                    first_page=start,
                    last_page=end,
                )
                expected_count = end - start + 1
                if not range_images or len(range_images) < expected_count:
                    raise ValueError(
                        f"Số trang yêu cầu OCR ({start}-{end}) vượt quá số trang thực tế của tệp PDF."
                    )
                for offset, img in enumerate(range_images):
                    processed = preprocess_image(img)
                    text = pytesseract.image_to_string(processed, lang=settings.ocr_languages)
                    pages.append(OcrPage(page_number=start + offset, text=text.strip()))
    elif ext in IMAGE_EXTENSIONS or (content_type or "").lower().startswith("image/"):
        images = [Image.open(BytesIO(file_bytes))]
        for idx, img in enumerate(images, start=1):
            processed = preprocess_image(img)
            text = pytesseract.image_to_string(processed, lang=settings.ocr_languages)
            pages.append(OcrPage(page_number=idx, text=text.strip()))
    else:
        raise ValueError(f"Định dạng tệp không hỗ trợ OCR: {filename}")

    return OcrExtractResponse(
        pages=pages,
        total_pages=len(pages),
        engine=f"tesseract-{settings.ocr_languages}",
    )
