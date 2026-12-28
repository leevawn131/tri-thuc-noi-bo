from io import BytesIO
from PIL import Image, ImageDraw
import pytest

from app.services.ocr_service import (
    _group_contiguous_pages,
    _parse_page_numbers,
    extract_text_with_ocr,
    preprocess_header_image,
    preprocess_image,
)


def test_preprocess_image_converts_to_grayscale():
    img = Image.new("RGB", (120, 40), color=(255, 255, 255))
    processed = preprocess_image(img)
    assert processed.mode == "L"


def test_preprocess_header_image_darkens_blue_ink():
    img = Image.new("RGB", (80, 40), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle((10, 10, 30, 30), fill=(0, 102, 204))

    processed = preprocess_header_image(img)
    assert processed.mode == "L"
    assert processed.getpixel((20, 20)) < 30
    assert processed.getpixel((5, 5)) >= 240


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


def test_parse_and_group_page_numbers():
    assert _parse_page_numbers(None) is None
    assert _parse_page_numbers("   ") is None
    assert _parse_page_numbers("4, 2, 2, 5") == [2, 4, 5]
    assert _group_contiguous_pages([1, 2, 3, 5, 7, 8]) == [(1, 3), (5, 5), (7, 8)]

    with pytest.raises(ValueError):
        _parse_page_numbers("0,2")
    with pytest.raises(ValueError):
        _parse_page_numbers("1,abc")
    with pytest.raises(ValueError):
        _parse_page_numbers("1,,3")


def test_ocr_pdf_selective_pages(monkeypatch):
    calls: list[tuple[int | None, int | None]] = []

    def fake_convert(_pdf_bytes, dpi=200, first_page=None, last_page=None):
        calls.append((first_page, last_page))
        count = (last_page - first_page + 1) if (first_page and last_page) else 4
        return [Image.new("RGB", (100, 40), color=(255, 255, 255)) for _ in range(count)]

    seen_idx = {"n": 0}

    def fake_tesseract(_img, lang="vie+eng"):
        seen_idx["n"] += 1
        return f"Nội dung trang được chọn {seen_idx['n']}"

    monkeypatch.setattr("app.services.ocr_service.convert_from_bytes", fake_convert)
    monkeypatch.setattr("app.services.ocr_service.pytesseract.image_to_string", fake_tesseract)

    res = extract_text_with_ocr(b"%PDF-1.4 fake", "mixed.pdf", "application/pdf", page_numbers=[2, 4])
    assert calls == [(2, 2), (4, 4)]
    assert res.total_pages == 2
    assert [p.page_number for p in res.pages] == [2, 4]
    assert "Nội dung trang được chọn 1" in res.pages[0].text
    assert "Nội dung trang được chọn 2" in res.pages[1].text


def test_ocr_pdf_uses_custom_pdf_dpi(monkeypatch):
    seen_dpis: list[int] = []

    def fake_convert(_pdf_bytes, dpi=200, first_page=None, last_page=None):
        seen_dpis.append(dpi)
        return [Image.new("RGB", (100, 40), color=(255, 255, 255))]

    monkeypatch.setattr("app.services.ocr_service.convert_from_bytes", fake_convert)
    monkeypatch.setattr(
        "app.services.ocr_service.pytesseract.image_to_string",
        lambda _img, lang="vie+eng": "Trang 300 DPI",
    )

    res = extract_text_with_ocr(b"%PDF-1.4 fake", "scan.pdf", "application/pdf", pdf_dpi=300)
    assert seen_dpis == [300]
    assert res.pages[0].text == "Trang 300 DPI"


def test_ocr_header_region_upscales_dpi_and_splits_columns(monkeypatch):
    seen_dpis: list[int] = []
    seen_configs: list[str] = []

    def fake_convert(_pdf_bytes, dpi=200, first_page=None, last_page=None):
        seen_dpis.append(dpi)
        return [Image.new("RGB", (1000, 1400), color=(255, 255, 255))]

    def fake_tesseract(_img, lang="vie+eng", config=""):
        seen_configs.append(config)
        return "Số: 134 /KH-ĐHV" if len(seen_configs) == 1 else "Nghệ An, ngày 11 tháng 11 năm 2026"

    monkeypatch.setattr("app.services.ocr_service.convert_from_bytes", fake_convert)
    monkeypatch.setattr("app.services.ocr_service.pytesseract.image_to_string", fake_tesseract)

    res = extract_text_with_ocr(
        b"%PDF-1.4 fake",
        "stamped.pdf",
        "application/pdf",
        page_numbers=[1],
        pdf_dpi=200,
        region="header",
    )
    assert seen_dpis == [300]
    assert seen_configs == ["--psm 6", "--psm 6"]
    assert "Số: 134 /KH-ĐHV" in res.pages[0].text
    assert "ngày 11 tháng 11 năm 2026" in res.pages[0].text

    with pytest.raises(ValueError):
        extract_text_with_ocr(
            b"%PDF-1.4 fake",
            "stamped.pdf",
            "application/pdf",
            region="invalid",
        )
