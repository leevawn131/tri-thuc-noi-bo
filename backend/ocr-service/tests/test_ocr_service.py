from io import BytesIO
from PIL import Image, ImageDraw
import pytest

from app.services.ocr_service import extract_text_with_ocr, preprocess_image


def test_preprocess_image_converts_to_grayscale():
    img = Image.new("RGB", (120, 40), color=(255, 255, 255))
    processed = preprocess_image(img)
    assert processed.mode == "L"


def test_unsupported_extension_raises():
    with pytest.raises(ValueError):
        extract_text_with_ocr(b"hello", "notes.txt", "text/plain")


def test_ocr_image_extracts_text_when_tesseract_installed(monkeypatch):
    img = Image.new("RGB", (300, 80), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 30), "TEST OCR", fill=(0, 0, 0))
    buf = BytesIO()
    img.save(buf, format="PNG")

    monkeypatch.setattr("app.services.ocr_service.pytesseract.image_to_string", lambda *_args, **_kw: "TEST OCR")
    res = extract_text_with_ocr(buf.getvalue(), "sample.png", "image/png")
    assert res.total_pages == 1
    assert "TEST OCR" in res.pages[0].text
