from datetime import date
import json
from pathlib import Path
import re
from typing import Any
import unicodedata
import httpx

ALLOWED_DOCUMENT_TYPES: tuple[str, ...] = (
    "Kế hoạch",
    "Quy định",
    "Thông báo",
    "Quyết định",
    "Hướng dẫn",
    "Công văn",
    "Quy trình",
    "Biên bản",
    "Khác",
)

_CODE_TYPE_PREFIXES: tuple[tuple[str, str], ...] = (
    ("/KH-", "Kế hoạch"),
    ("/KH/", "Kế hoạch"),
    ("/QĐ-", "Quyết định"),
    ("/QD-", "Quyết định"),
    ("/QC-", "Quy định"),
    ("/CS-", "Quy định"),
    ("/TB-", "Thông báo"),
    ("/HD-", "Hướng dẫn"),
    ("/CV-", "Công văn"),
    ("/QT-", "Quy trình"),
    ("/BB-", "Biên bản"),
)

_KEYWORD_TYPE_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("kế hoạch", "ke hoach"), "Kế hoạch"),
    (("quyết định", "quyet dinh"), "Quyết định"),
    (("quy trình", "quy trinh"), "Quy trình"),
    (("thông báo", "thong bao"), "Thông báo"),
    (("hướng dẫn", "huong dan", "kịch bản", "kich ban"), "Hướng dẫn"),
    (("công văn", "cong van"), "Công văn"),
    (("biên bản", "bien ban"), "Biên bản"),
    (("quy định", "quy dinh", "quy chế", "quy che", "chính sách", "chinh sach", "nội quy"), "Quy định"),
)

_HEADLINE_DOC_TYPES = (
    "KẾ HOẠCH",
    "QUYẾT ĐỊNH",
    "QUY ĐỊNH",
    "QUY CHẾ",
    "CHÍNH SÁCH",
    "THÔNG BÁO",
    "HƯỚNG DẪN",
    "CÔNG VĂN",
    "QUY TRÌNH",
    "BIÊN BẢN",
)


def _strip_accents(text: str) -> str:
    if not text:
        return ""
    replaced = text.replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFD", replaced)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


_HEADLINE_ASCII_MAP: dict[str, str] = {_strip_accents(kw): kw for kw in _HEADLINE_DOC_TYPES}


def _strip_thinking_tags(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()


def _clean_line(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def _clean_nullable(value: Any, *, max_len: int | None = None) -> str | None:
    if value is None:
        return None
    cleaned = _clean_line(str(value))
    if not cleaned or cleaned.lower() in {"null", "none", "không rõ", "n/a"}:
        return None
    if max_len and len(cleaned) > max_len:
        return cleaned[:max_len].rstrip()
    return cleaned


def _parse_valid_iso_date(value: Any) -> str | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw or raw.lower() in {"null", "none"}:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}", raw):
        try:
            return date.fromisoformat(raw[:10]).isoformat()
        except ValueError:
            return None
    m = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$", raw)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None
    return None


def normalize_document_type(raw_type: str | None, fallback: str = "Khác") -> str:
    cleaned = _clean_nullable(raw_type)
    if not cleaned:
        return fallback
    for allowed in ALLOWED_DOCUMENT_TYPES:
        if cleaned.lower() == allowed.lower():
            return allowed
    lowered = cleaned.lower()
    for keywords, mapped in _KEYWORD_TYPE_RULES:
        if any(kw in lowered for kw in keywords):
            return mapped
    return fallback


def _normalize_doc_code(raw: str | None) -> str | None:
    cleaned = _clean_nullable(raw, max_len=120)
    if not cleaned:
        return None
    stripped = re.sub(
        r"^(?:S[ốôoồổộ]\s*hiệu|S[ốôoồổộ]|Mã\s*(?:văn\s*bản|tài\s*liệu|số))\s*[:.]?\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()
    stripped = re.sub(r"\s*[.,]+\s*/\s*", "/", stripped)
    stripped = re.sub(r"\s*/\s*", "/", stripped)
    stripped = re.sub(r"\s*-\s*", "-", stripped)
    stripped = re.sub(r"\s+", "", stripped)
    if not stripped or stripped.startswith("/") or stripped.endswith("/") or len(stripped) < 3:
        return None
    if re.fullmatch(r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}", stripped):
        return None
    return stripped[:120]


def _reconcile_code_suffix_with_body(code: str | None, full_text: str) -> str | None:
    normalized = _normalize_doc_code(code)
    if not normalized or "/" not in normalized:
        return normalized
    prefix, cur_suffix = normalized.split("/", 1)
    m_body = re.search(
        r"S[ốôo]\s*:\s*/([A-ZĐÂĂÊÔƠƯ0-9._-]+(?:\s*-\s*[A-ZĐÂĂÊÔƠƯ0-9._-]+)*)",
        (full_text or "")[:1200],
        flags=re.IGNORECASE,
    )
    if m_body:
        body_suffix = re.sub(r"\s+", "", m_body.group(1))
        if _strip_accents(cur_suffix).upper() == _strip_accents(body_suffix).upper():
            return f"{prefix}/{body_suffix}"[:120]
    return normalized


def _has_valid_doc_code(code: str | None) -> bool:
    return bool(
        code
        and not code.startswith("/")
        and not code.endswith("/")
        and any(ch.isdigit() for ch in code)
        and ("/" in code or "-" in code)
    )


def _extract_doc_code_from_text(text: str) -> str | None:
    if not text:
        return None
    head = text[:1800]
    m = re.search(
        r"S[ốôoồổộ60]\s*[:.]?\s*([0-9]{1,5}(?:[A-Z0-9._-]*)?)\s*[.,]?\s*/\s*"
        r"([A-ZĐÂĂÊÔƠƯ][A-ZĐÂĂÊÔƠƯ0-9._-]*(?:\s*-\s*[A-ZĐÂĂÊÔƠƯ0-9._-]+)*)",
        head,
        flags=re.IGNORECASE,
    )
    if m:
        candidate = _normalize_doc_code(f"{m.group(1)}/{m.group(2)}")
        if candidate:
            return candidate

    m_alt = re.search(
        r"(?:Số hiệu|Mã văn bản|Mã tài liệu|Mã số(?!\s+thuế))\s*[:.]\s*([A-ZĐÂĂÊÔƠƯ0-9][A-ZĐÂĂÊÔƠƯ0-9./-]{2,})",
        head,
        flags=re.IGNORECASE,
    )
    if m_alt:
        candidate = _normalize_doc_code(m_alt.group(1))
        if candidate:
            return candidate

    m_bare = re.search(
        r"(?<![0-9/])\b([0-9]{1,5}[A-Z]?)\s*[.,]?\s*/\s*([A-ZĐÂĂÊÔƠƯ]{2,6}(?:-[A-ZĐÂĂÊÔƠƯ0-9]{2,14})+)\b",
        head[:700],
    )
    if m_bare:
        candidate = _normalize_doc_code(f"{m_bare.group(1)}/{m_bare.group(2)}")
        if candidate:
            return candidate
    return None


def _extract_issued_date_from_text(text: str) -> str | None:
    if not text:
        return None
    head = text[:2000]
    m = re.search(
        r"ng[àáảãạa]y\s+(\d{1,2})\s+th[áàảãạăắằẳẵặâấầẩẫậa]ng\s+(\d{1,2})\s*n[ăắằẳẵặâấầẩẫậa]m\s*(\d{4})",
        head,
        flags=re.IGNORECASE,
    )
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            pass

    m_slash = re.search(
        r"(?:ngày|ban hành ngày)\s*[:.]?\s*(\d{1,2})[/-](\d{1,2})[/-](\d{4})",
        head,
        flags=re.IGNORECASE,
    )
    if m_slash:
        try:
            return date(int(m_slash.group(3)), int(m_slash.group(2)), int(m_slash.group(1))).isoformat()
        except ValueError:
            pass
    return None


def _infer_doc_type(
    head_text: str,
    doc_code: str | None,
    title: str | None,
    filename: str,
    *,
    secondary_head_text: str = "",
) -> str:
    # 1. Dòng tiêu đề độc lập (so sánh không dấu để chịu được lỗi dấu OCR như 'KE HOẠCH')
    for src in (head_text, secondary_head_text):
        for raw_line in (src or "")[:1800].splitlines()[:22]:
            line = _clean_line(raw_line)
            if not line or len(line) > 45:
                continue
            ascii_upper = _strip_accents(line).upper()
            if ascii_upper in _HEADLINE_ASCII_MAP:
                return normalize_document_type(_HEADLINE_ASCII_MAP[ascii_upper])

    # 2. Suy từ hậu tố / tiền tố mã văn bản (ví dụ /KH-ĐHV, /QĐ-, QT-...)
    if doc_code:
        upper_code = doc_code.upper()
        for prefix, doc_type in _CODE_TYPE_PREFIXES:
            if prefix in upper_code:
                return doc_type
        ascii_code = _strip_accents(upper_code)
        for prefix, doc_type in _CODE_TYPE_PREFIXES:
            if _strip_accents(prefix) in ascii_code:
                return doc_type
        if ascii_code.startswith("QT-"):
            return "Quy trình"
        if ascii_code.startswith("CS-"):
            return "Quy định"
        if ascii_code.startswith(("HD-", "SCRIPT-")):
            return "Hướng dẫn"

    # 3. Dòng tiêu đề ngắn mở đầu trực tiếp bằng từ khóa loại văn bản (không phải câu dài)
    for raw_line in (head_text or "")[:1800].splitlines()[:20]:
        line = _clean_line(raw_line)
        if not line or len(line) > 75 or ". " in line:
            continue
        lowered = line.lower()
        for keywords, doc_type in _KEYWORD_TYPE_RULES:
            if any(lowered.startswith(f"{kw} ") or lowered == kw for kw in keywords):
                return doc_type

    combined = f"{title or ''} {filename}".lower().replace("_", " ")
    for keywords, doc_type in _KEYWORD_TYPE_RULES:
        if any(kw in combined for kw in keywords):
            return doc_type
    return "Khác"


def _smart_title_case_agency(raw: str) -> str:
    cleaned = _clean_line(raw)
    if not cleaned:
        return ""
    if cleaned.isupper():
        lower_words = {"và", "của", "về", "việc", "cho", "tại", "trong", "các", "nhân", "học"}
        words = cleaned.lower().split()
        out = []
        for idx, word in enumerate(words):
            if idx > 0 and word in lower_words:
                out.append(word)
            elif "&" in word or len(word) <= 3 and word.isalpha() and word in {"it", "cn", "đt"}:
                out.append(word.upper())
            else:
                out.append(word[:1].upper() + word[1:])
        return " ".join(out)
    return cleaned


def _extract_issuing_body(header_sources: list[str]) -> str | None:
    skip_patterns = (
        "CỘNG HÒA",
        "ĐỘC LẬP",
        "SỐ:",
        "NGÀY ",
    )
    for src in header_sources:
        if not src:
            continue
        candidates: list[str] = []
        for raw_line in src[:1200].splitlines()[:14]:
            line = _clean_line(raw_line).strip("-_¯—= ")
            if not line or len(line) < 4:
                continue
            upper = line.upper()
            if any(pat in upper for pat in skip_patterns):
                break
            if any(kw in upper for kw in _HEADLINE_DOC_TYPES):
                break
            # Strip trailing motto fragments if OCR merged 2 columns
            for split_kw in ("CỘNG HÒA", "ĐỘC LẬP"):
                if split_kw in upper:
                    line = _clean_line(line[: upper.index(split_kw)])
            if line and len(line) >= 4:
                candidates.append(line)
        if candidates:
            # Prefer specific unit line (usually 2nd line under parent ministry/company)
            chosen = candidates[-1] if len(candidates) >= 2 else candidates[0]
            return _smart_title_case_agency(chosen)[:255]
    return None


def _extract_official_title(head_text: str, filename: str, sections: list[dict]) -> str:
    lines = [_clean_line(ln) for ln in (head_text or "")[:2000].splitlines()]
    lines = [ln for ln in lines if ln and not re.match(r"^[-_¯—=.]+$", ln)]

    for idx, line in enumerate(lines[:20]):
        upper = line.upper()
        matched_head = next((kw for kw in _HEADLINE_DOC_TYPES if upper == kw), None)
        if matched_head:
            sub_lines: list[str] = []
            for follow in lines[idx + 1 : idx + 6]:
                if len(follow) > 180 or follow.upper().startswith(("I.", "II.", "1.", "ĐIỀU ", "CHƯƠNG ")):
                    break
                if re.match(r"^(Thực hiện|Căn cứ|Theo|Kính gửi)\b", follow, flags=re.IGNORECASE):
                    break
                sub_lines.append(follow)
                if len(" ".join(sub_lines)) > 200:
                    break
            if sub_lines:
                subtitle = _clean_line(" ".join(sub_lines))
                lead_word = matched_head.capitalize()
                if subtitle.lower().startswith(("về việc", "v/v")):
                    return f"{lead_word} {subtitle[0].lower() + subtitle[1:]}"[:250]
                return f"{lead_word}: {subtitle}"[:250]

    for sec in sections:
        h = _clean_line(sec.get("heading", ""))
        if h and not h.lower().startswith(("nội dung trang", "mục nội dung")):
            return h[:250]

    stem = Path(filename or "Tài liệu nội bộ").stem.replace("_", " ").strip()
    return stem[:250] or filename


def _extract_signer_and_recipients(tail_text: str) -> tuple[str | None, str | None]:
    if not tail_text:
        return None, None
    tail = tail_text[-2000:]

    recipients: str | None = None
    rec_match = re.search(
        r"Nơi nhận\s*:\s*([\s\S]{1,700})",
        tail,
        flags=re.IGNORECASE,
    )
    if rec_match:
        block = rec_match.group(1)
        items: list[str] = []
        for raw_ln in block.splitlines():
            ln = _clean_line(raw_ln)
            if not ln:
                continue
            upper = ln.upper()
            if any(
                stop in upper
                for stop in (
                    "KT.",
                    "TM.",
                    "HIỆU TRƯỞNG",
                    "PHÓ HIỆU TRƯỞNG",
                    "GIÁM ĐỐC",
                    "TRƯỞNG PHÒNG",
                    "CHỦ TỊCH",
                )
            ):
                break
            cleaned_item = re.sub(r"^[-•*+]\s*", "", ln).rstrip(";.")
            if cleaned_item and not cleaned_item.lower().startswith("lưu:"):
                items.append(cleaned_item)
            elif cleaned_item.lower().startswith("lưu:"):
                break
        if items:
            recipients = "; ".join(items)[:1000]

    signer: str | None = None
    title_pattern = re.compile(
        r"(?:KT\.|TM\.|HIỆU TRƯỞNG|PHÓ HIỆU TRƯỞNG|TỔNG GIÁM ĐỐC|GIÁM ĐỐC|PHÓ GIÁM ĐỐC|TRƯỞNG PHÒNG|CHỦ TỊCH)",
        flags=re.IGNORECASE,
    )
    tail_lines = [_clean_line(ln) for ln in tail.splitlines() if _clean_line(ln)]
    title_idx = -1
    for i, ln in enumerate(tail_lines):
        if title_pattern.search(ln):
            title_idx = i
    if title_idx != -1:
        for cand in tail_lines[title_idx + 1 : title_idx + 6]:
            if len(cand) < 5 or len(cand) > 80:
                continue
            if any(ch.isdigit() for ch in cand) or cand.startswith("-"):
                continue
            if title_pattern.search(cand) or cand.isupper():
                continue
            if cand.lower().startswith(("nơi nhận", "lưu:")):
                continue
            if sum(1 for ch in cand if ch.islower()) >= 2:
                signer = cand[:255]
                break
    return signer, recipients


def _extract_validity_dates(full_text: str) -> tuple[str | None, str | None, str | None]:
    if not full_text:
        return None, None, None

    explicit_range = re.search(
        r"(?:hiệu lực|áp dụng|thực hiện|thời hạn)\s*(?:từ ngày|kể từ ngày)?\s*"
        r"(\d{1,2})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{4})\s*(?:đến|tới|-|–)\s*(?:ngày)?\s*"
        r"(\d{1,2})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{4})",
        full_text,
        flags=re.IGNORECASE,
    )
    if explicit_range:
        try:
            d_from = date(int(explicit_range.group(3)), int(explicit_range.group(2)), int(explicit_range.group(1)))
            d_to = date(int(explicit_range.group(6)), int(explicit_range.group(5)), int(explicit_range.group(4)))
            if d_from <= d_to:
                note = f"{d_from.strftime('%d/%m/%Y')} – {d_to.strftime('%d/%m/%Y')}"
                return d_from.isoformat(), d_to.isoformat(), note
        except ValueError:
            pass

    parsed_dates: list[date] = []
    # Match full dates like 15 /11/2026
    for m in re.finditer(r"(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})", full_text):
        try:
            parsed_dates.append(date(int(m.group(3)), int(m.group(2)), int(m.group(1))))
        except ValueError:
            continue

    # Match short start dates in ranges like "26 - 27/11/2026" or "29/11 - 01/12/2026"
    for m in re.finditer(
        r"(\d{1,2})\s*(?:/\s*(\d{1,2})\s*)?[-–]\s*(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})",
        full_text,
    ):
        year = int(m.group(5))
        month_end = int(m.group(4))
        month_start = int(m.group(2)) if m.group(2) else month_end
        try:
            parsed_dates.append(date(year, month_start, int(m.group(1))))
            parsed_dates.append(date(year, month_end, int(m.group(3))))
        except ValueError:
            continue

    period_match = re.search(
        r"(học kỳ\s+[IVX0-9]+\s+năm học\s+\d{4}\s*[-–]\s*\d{4})",
        full_text,
        flags=re.IGNORECASE,
    )
    period_suffix = f" ({_clean_line(period_match.group(1))})" if period_match else ""

    if len(parsed_dates) >= 2:
        d_min = min(parsed_dates)
        d_max = max(parsed_dates)
        if d_min <= d_max:
            note = f"{d_min.strftime('%d/%m/%Y')} – {d_max.strftime('%d/%m/%Y')}{period_suffix}"
            return d_min.isoformat(), d_max.isoformat(), note

    if period_match:
        return None, None, _clean_line(period_match.group(1))

    eff_from_match = re.search(
        r"(?:có hiệu lực|áp dụng)\s*(?:kể từ|từ)\s*ngày\s*(\d{1,2})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{4})",
        full_text,
        flags=re.IGNORECASE,
    )
    if eff_from_match:
        try:
            d_from = date(int(eff_from_match.group(3)), int(eff_from_match.group(2)), int(eff_from_match.group(1)))
            return d_from.isoformat(), None, f"Hiệu lực từ {d_from.strftime('%d/%m/%Y')}"
        except ValueError:
            pass

    return None, None, None


def _build_extractive_summary(title: str, full_text: str, sections: list[dict]) -> str:
    headings = []
    for sec in sections:
        h = _clean_line(sec.get("heading", ""))
        if h and not h.lower().startswith(("nội dung trang", "mục nội dung")) and h not in headings:
            headings.append(h)
        if len(headings) >= 4:
            break

    sentences = re.split(r"(?<=[.!?])\s+", _clean_line(full_text[:1500]))
    meaningful = [s for s in sentences if len(s) >= 35 and "CỘNG HÒA" not in s.upper()][:2]

    parts = [s if s.endswith(".") else f"{s}." for s in meaningful]
    if not parts:
        parts.append(f"Tài liệu “{title}” cung cấp quy định và hướng dẫn thực hiện nội bộ.")
    if headings:
        parts.append(f"Các nội dung chính gồm: {'; '.join(headings)}.")
    summary = " ".join(parts)
    return summary[:1200]


def extract_metadata_by_rules(
    full_text: str,
    sections: list[dict],
    filename: str,
    header_ocr_text: str = "",
) -> dict[str, Any]:
    raw_code = _extract_doc_code_from_text(header_ocr_text) or _extract_doc_code_from_text(full_text)
    doc_code = _reconcile_code_suffix_with_body(raw_code, full_text)
    issued_date = _extract_issued_date_from_text(header_ocr_text) or _extract_issued_date_from_text(full_text)
    issuing_body = _extract_issuing_body([full_text, header_ocr_text])
    title = _extract_official_title(full_text or header_ocr_text, filename, sections)
    doc_type = _infer_doc_type(
        full_text,
        doc_code,
        title,
        filename,
        secondary_head_text=header_ocr_text,
    )
    effective_from, effective_to, validity_note = _extract_validity_dates(full_text)
    signer, recipients = _extract_signer_and_recipients(full_text)
    if recipients:
        recipients = re.sub(r"\s*;\s*", "; ", recipients).strip(" ;.,")[:1000] or None
    summary = _build_extractive_summary(title, full_text, sections)

    return {
        "document_code": doc_code,
        "document_type": doc_type,
        "title": title,
        "summary": summary,
        "issuing_body": issuing_body,
        "issued_date": issued_date,
        "effective_from": effective_from,
        "effective_to": effective_to,
        "validity_note": validity_note,
        "signer": signer,
        "recipients": recipients,
    }


def merge_metadata(
    rule_meta: dict[str, Any],
    llm_meta: dict[str, Any] | None,
    *,
    full_text: str = "",
) -> dict[str, Any]:
    merged = dict(rule_meta)
    llm = llm_meta or {}

    if llm:
        for text_key, limit in (
            ("title", 250),
            ("summary", 1500),
            ("issuing_body", 255),
            ("validity_note", 500),
            ("signer", 255),
            ("recipients", 1000),
        ):
            val = _clean_nullable(llm.get(text_key), max_len=limit)
            if val:
                merged[text_key] = val

        # Ưu tiên mã văn bản đã xác thực từ annotation/rule; chỉ dùng LLM nếu rule chưa trích được mã hợp lệ
        rule_code = _normalize_doc_code(merged.get("document_code"))
        if rule_code:
            merged["document_code"] = rule_code
        llm_code = _normalize_doc_code(llm.get("document_code"))
        if llm_code and full_text:
            llm_code = _reconcile_code_suffix_with_body(llm_code, full_text)
        if llm_code and not _has_valid_doc_code(merged.get("document_code")):
            merged["document_code"] = llm_code

        llm_type = _clean_nullable(llm.get("document_type"))
        if llm_type:
            merged["document_type"] = normalize_document_type(llm_type, fallback=merged.get("document_type", "Khác"))

        for date_key in ("issued_date", "effective_from", "effective_to"):
            llm_date = _parse_valid_iso_date(llm.get(date_key))
            if llm_date:
                merged[date_key] = llm_date

    if merged.get("issuing_body"):
        merged["issuing_body"] = _smart_title_case_agency(merged["issuing_body"])[:255]
    if merged.get("recipients"):
        merged["recipients"] = (
            re.sub(r"\s*;\s*", "; ", str(merged["recipients"])).strip(" ;.,")[:1000] or None
        )

    # Enforce logical date ordering
    if merged.get("effective_from") and merged.get("effective_to"):
        if merged["effective_from"] > merged["effective_to"]:
            merged["effective_to"] = None

    merged["document_type"] = normalize_document_type(merged.get("document_type"), fallback="Khác")
    if not _clean_nullable(merged.get("summary")):
        merged["summary"] = rule_meta.get("summary") or f"Tài liệu {merged['document_type']}: {merged.get('title', '')}."
    return merged


def _build_metadata_prompt_inputs(
    full_text: str,
    sections: list[dict],
    filename: str,
    header_ocr_text: str = "",
) -> tuple[str, str]:
    system_prompt = (
        "Bạn là trợ lý phân tích văn bản hành chính và tài liệu nội bộ doanh nghiệp.\n"
        "Hãy đọc ngữ cảnh văn bản và trả về DUY NHẤT một đối tượng JSON hợp lệ bằng tiếng Việt theo đúng schema:\n"
        "{\n"
        '  "document_code": string | null,\n'
        '  "document_type": một trong ["Kế hoạch", "Quy định", "Thông báo", "Quyết định", "Hướng dẫn", "Công văn", "Quy trình", "Biên bản", "Khác"],\n'
        '  "title": string,\n'
        '  "summary": string (tóm tắt súc tích 2-4 câu nêu rõ mục đích, nội dung cốt lõi và mốc thời gian/đối tượng nếu có),\n'
        '  "issuing_body": string | null,\n'
        '  "issued_date": "YYYY-MM-DD" | null,\n'
        '  "effective_from": "YYYY-MM-DD" | null,\n'
        '  "effective_to": "YYYY-MM-DD" | null,\n'
        '  "validity_note": string | null,\n'
        '  "signer": string | null,\n'
        '  "recipients": string | null\n'
        "}\n"
        "Không bịa thông tin không có trong văn bản; trường nào không có hãy để null."
    )

    headings_preview = "\n".join(
        f"- {sec.get('location', '')}: {sec.get('heading', '')}"
        for sec in sections[:18]
        if sec.get("heading")
    )
    head_slice = (full_text or "")[:3200]
    tail_slice = (full_text or "")[-1400:] if len(full_text or "") > 3200 else ""

    parts = [f"Tên tệp gốc: {filename}"]
    if header_ocr_text:
        parts.append(
            "THÔNG TIN ĐẦU TRANG ĐÃ XÁC THỰC (ưu tiên dùng đúng mã số và ngày ban hành này):\n"
            f"{header_ocr_text[:1200]}"
        )
    parts.append(f"PHẦN ĐẦU VĂN BẢN:\n{head_slice}")
    if headings_preview:
        parts.append(f"CÁC MỤC CHÍNH:\n{headings_preview}")
    if tail_slice:
        parts.append(f"PHẦN CUỐI VĂN BẢN:\n{tail_slice}")

    return system_prompt, "\n\n".join(parts)


async def extract_document_metadata_with_ai(
    full_text: str,
    sections: list[dict],
    filename: str,
    *,
    header_ocr_text: str = "",
    ollama_base_url: str,
    ollama_model: str,
    timeout_seconds: float = 60.0,
) -> tuple[dict[str, Any], bool]:
    rule_meta = extract_metadata_by_rules(
        full_text,
        sections,
        filename,
        header_ocr_text=header_ocr_text,
    )
    system_prompt, user_prompt = _build_metadata_prompt_inputs(
        full_text,
        sections,
        filename,
        header_ocr_text=header_ocr_text,
    )

    body: dict[str, Any] = {
        "model": ollama_model,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1, "num_ctx": 4096},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if "qwen3" in ollama_model.lower():
        body["think"] = False

    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(f"{ollama_base_url.rstrip('/')}/api/chat", json=body)
            resp.raise_for_status()
            raw_content = _strip_thinking_tags(resp.json().get("message", {}).get("content", ""))
            # Strip accidental markdown code fences if a model emits them despite format="json"
            raw_content = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_content.strip())
            parsed_json = json.loads(raw_content)
            if isinstance(parsed_json, dict):
                return merge_metadata(rule_meta, parsed_json, full_text=full_text), True
    except Exception:
        pass

    return rule_meta, False
