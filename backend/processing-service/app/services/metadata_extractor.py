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


_BASIS_LINE_RE = re.compile(
    r"^\s*(?:Căn\s+cứ|Theo|Thực\s+hiện|Dựa\s+vào|Xét\s+đề\s+nghị|Viện\s+dẫn)\b",
    flags=re.IGNORECASE,
)
_ENFORCEMENT_RE = re.compile(r"^\s*(?:Điều\s+\d+[^.\n]*(?:hiệu\s+lực|thi\s+hành)|Hiệu\s+lực\s+thi\s+hành)", flags=re.IGNORECASE)
_SIGNATURE_START_RE = re.compile(r"^\s*(?:Nơi\s+nhận\s*:|KT\.|TM\.|HIỆU\s+TRƯỞNG|PHÓ\s+HIỆU\s+TRƯỞNG|GIÁM\s+ĐỐC|TRƯỞNG\s+PHÒNG|CHỦ\s+TỊCH)", flags=re.IGNORECASE)
_ATTACHED_START_RE = re.compile(r"^\s*(?:PHỤ\s+LỤC\b|(?:QUY\s+CHẾ|QUY\s+ĐỊNH)\s+(?:[^\n]{0,120})?(?:kèm\s+theo|ban\s+hành\s+kèm))", flags=re.IGNORECASE)

_VALID_AGENCY_KEYWORDS = (
    "BỘ ", "TRƯỜNG", "ĐẠI HỌC", "HỌC VIỆN", "UBND", "ỦY BAN", "SỞ ", "PHÒNG ",
    "KHOA ", "VIỆN ", "TRUNG TÂM", "CÔNG ĐOÀN", "LIÊN ĐOÀN", "HỘI ĐỒNG", "HỘI ",
    "ĐOÀN ", "BAN ", "CÔNG TY", "CHÍNH PHỦ", "THỦ TƯỚNG", "ĐẢNG ỦY", "TỔNG CỤC", "CỤC ",
)
_TABLE_OR_AWARD_NOISE_RE = re.compile(
    r"(?:^\s*\d+\s+|^\s*STT\b|\b(?:Nhất|Nhì|Ba|Khuyến\s+khích|HCV|HCB|HCĐ|Đơn\s+nam|Đơn\s+nữ|Đôi\s+nam|Đôi\s+nữ|Đội\s+số\s+\d+|Cầu\s+lông|Bóng\s+chuyền|Bóng\s+bàn|Bóng\s+đá|Kéo\s+co)\b|[|;\t])",
    flags=re.IGNORECASE,
)


def segment_document_zones(full_text: str) -> dict[str, str]:
    """Partition Vietnamese administrative text into distinct semantic zones.

    Prevents codes/dates inside 'Căn cứ/Theo/Thực hiện' from leaking into header metadata!
    """
    lines = (full_text or "").replace("\r\n", "\n").splitlines()
    zones: dict[str, list[str]] = {
        "header_zone": [],
        "basis_zone": [],
        "body_zone": [],
        "enforcement_zone": [],
        "signature_zone": [],
        "attached_zone": [],
    }
    state = "header_zone"
    seen_article = False
    for raw_ln in lines:
        ln = _clean_line(raw_ln)
        if not ln:
            continue
        if (state in {"header_zone", "basis_zone"} or (state == "body_zone" and not seen_article)) and _BASIS_LINE_RE.match(ln):
            state = "basis_zone"
        elif state in {"header_zone", "basis_zone"} and re.match(r"^(?:QUYẾT\s+ĐỊNH|Điều\s+\d+|I\.\s+|1\.\s+)", ln, flags=re.IGNORECASE):
            # Keep standalone 'QUYẾT ĐỊNH' headline only as zone transition when followed by body/basis
            if ln.upper() == "QUYẾT ĐỊNH" and state == "header_zone":
                zones["header_zone"].append(ln)
                state = "body_zone"
                continue
            if re.match(r"^Điều\s+\d+", ln, flags=re.IGNORECASE):
                seen_article = True
            state = "body_zone"
        elif _ATTACHED_START_RE.match(ln) and state in {"body_zone", "enforcement_zone", "signature_zone"}:
            state = "attached_zone"
        elif state == "body_zone" and _ENFORCEMENT_RE.match(ln):
            state = "enforcement_zone"
        elif state in {"body_zone", "enforcement_zone"} and _SIGNATURE_START_RE.match(ln):
            state = "signature_zone"
        elif re.match(r"^Điều\s+\d+", ln, flags=re.IGNORECASE):
            seen_article = True
        zones[state].append(ln)
    return {k: "\n".join(v) for k, v in zones.items()}


def extract_referenced_documents(basis_zone: str) -> list[dict[str, Any]]:
    """Extract cited/basis document codes & dates separately from the document's own metadata."""
    refs: list[dict[str, Any]] = []
    seen: set[str] = set()
    code_re = re.compile(
        r"(?:số\s*)?(\d{1,5}[A-Za-z]?\s*/\s*[A-ZĐÂĂÊÔƠƯ][A-ZĐÂĂÊÔƠƯ0-9._-]*(?:\s*-\s*[A-ZĐÂĂÊÔƠƯ0-9._-]+)*)",
        flags=re.IGNORECASE,
    )
    for ln in (basis_zone or "").splitlines():
        if not ln.strip():
            continue
        for m in code_re.finditer(ln):
            code = _normalize_doc_code(m.group(1))
            if not code or not _has_valid_doc_code(code):
                continue
            norm_k = _strip_accents(code).upper()
            if norm_k in seen:
                continue
            seen.add(norm_k)
            tail = ln[m.end() : m.end() + 60]
            ref_date = _extract_issued_date_from_text(tail) or _extract_issued_date_from_text(ln)
            refs.append(
                {
                    "code": code,
                    "norm_code": norm_k,
                    "issued_date": ref_date,
                    "excerpt": _clean_line(ln)[:240],
                    "page": 1,
                    "relation_type": "BASIS",
                }
            )
    return refs


def _is_plausible_issuing_body(line: str) -> bool:
    cleaned = _clean_line(line).strip("-_¯—= ")
    if not cleaned or len(cleaned) < 4 or len(cleaned) > 120:
        return False
    if _TABLE_OR_AWARD_NOISE_RE.search(cleaned):
        return False
    upper = cleaned.upper()
    if any(bad in upper for bad in ("CỘNG HÒA", "ĐỘC LẬP", "KÍNH GỬI", "CĂN CỨ", "SỐ:", "NGÀY ")):
        return False
    # Require an explicit organizational / agency keyword (no more arbitrary last header line!)
    return any(kw in f"{upper} " for kw in _VALID_AGENCY_KEYWORDS)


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
            if line and _is_plausible_issuing_body(line):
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


_DATE_RE_DMY = r"(\d{1,2})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{4})"


def _parse_dmy_tuple(d_s: str, m_s: str, y_s: str) -> date | None:
    try:
        return date(int(y_s), int(m_s), int(d_s))
    except ValueError:
        return None


def _extract_milestones(full_text: str) -> list[dict[str, Any]]:
    """Extract non-validity business milestones (exam schedules, deadlines, referenced dates)."""
    if not full_text:
        return []
    milestones: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    patterns = (
        ("EXAM_DATE", r"(?:lịch thi|ngày thi|tổ chức thi)[^.\n]{0,80}?(\d{1,2})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{4})"),
        ("SUBMISSION_DEADLINE", r"(?:hạn nộp|nộp hồ sơ|hạn cuối|chậm nhất)[^.\n]{0,80}?(\d{1,2})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{4})"),
        ("REFERENCED_DATE", r"(?:căn cứ|theo|viện dẫn)[^.\n]{0,80}?ng[àa]y\s+(\d{1,2})\s*(?:th[áa]ng|[/-])\s*(\d{1,2})\s*(?:n[ăa]m|[/-])\s*(\d{4})"),
    )
    for kind, pat in patterns:
        for m in re.finditer(pat, full_text, flags=re.IGNORECASE):
            d = _parse_dmy_tuple(m.group(1), m.group(2), m.group(3))
            if not d:
                continue
            key = (kind, d.isoformat())
            if key in seen:
                continue
            seen.add(key)
            milestones.append(
                {
                    "kind": kind,
                    "date": d.isoformat(),
                    "evidence": _clean_line(m.group(0))[:220],
                }
            )
            if len(milestones) >= 20:
                return milestones
    return milestones


def _extract_validity_dates(
    full_text: str,
    *,
    issued_date: str | None = None,
) -> tuple[str | None, str | None, str | None, str, dict[str, Any]]:
    """Context-aware semantic validity date extraction.

    NEVER computes min/max across all dates in the document!
    Returns (effective_from, effective_to, validity_note, validity_mode, evidence_dict).
    """
    if not full_text:
        return None, None, None, "UNKNOWN", {}

    evidence: dict[str, Any] = {}
    period_match = re.search(
        r"(học kỳ\s+[IVX0-9]+\s+năm học\s+\d{4}\s*[-–]\s*\d{4})",
        full_text,
        flags=re.IGNORECASE,
    )
    period_note = _clean_line(period_match.group(1)) if period_match else ""

    # 1. Explicit bounded range tied to validity/application/implementation phrase
    explicit_range = re.search(
        r"(?:có\s+hiệu\s+lực|hiệu\s+lực|áp\s+dụng|thời\s+hạn(?:\s+áp\s+dụng|\s+thực\s+hiện)?)"
        r"[^.\n]{0,40}?(?:kể\s+từ|từ)\s*(?:ngày)?\s*"
        + _DATE_RE_DMY
        + r"\s*(?:đến\s+hết|đến|tới|-|–)\s*(?:ngày)?\s*"
        + _DATE_RE_DMY,
        full_text,
        flags=re.IGNORECASE,
    )
    if explicit_range:
        d_from = _parse_dmy_tuple(explicit_range.group(1), explicit_range.group(2), explicit_range.group(3))
        d_to = _parse_dmy_tuple(explicit_range.group(4), explicit_range.group(5), explicit_range.group(6))
        snippet = _clean_line(explicit_range.group(0))[:240]
        if d_from and d_to:
            suffix = f" ({period_note})" if period_note else ""
            if d_from > d_to:
                evidence["effective_from"] = {"excerpt": snippet, "method": "rule"}
                evidence["effective_to"] = {"excerpt": snippet, "method": "rule"}
                return (
                    d_from.isoformat(),
                    d_to.isoformat(),
                    f"Xung đột khoảng ngày: {d_from.strftime('%d/%m/%Y')} > {d_to.strftime('%d/%m/%Y')}",
                    "CONFLICT",
                    evidence,
                )
            note = f"{d_from.strftime('%d/%m/%Y')} – {d_to.strftime('%d/%m/%Y')}{suffix}"
            evidence["effective_from"] = {"excerpt": snippet, "method": "rule"}
            evidence["effective_to"] = {"excerpt": snippet, "method": "rule"}
            return d_from.isoformat(), d_to.isoformat(), note, "BOUNDED", evidence

    # 2. Independent "có hiệu lực từ ngày ..." / "áp dụng từ ngày ..."
    eff_from: date | None = None
    eff_to: date | None = None
    eff_from_match = re.search(
        r"(?:có\s+hiệu\s+lực|hiệu\s+lực\s+thi\s+hành|bắt\s+đầu\s+áp\s+dụng|áp\s+dụng)"
        r"[^.\n]{0,30}?(?:kể\s+từ|từ)\s*ngày\s*" + _DATE_RE_DMY,
        full_text,
        flags=re.IGNORECASE,
    )
    if eff_from_match:
        eff_from = _parse_dmy_tuple(eff_from_match.group(1), eff_from_match.group(2), eff_from_match.group(3))
        if eff_from:
            evidence["effective_from"] = {"excerpt": _clean_line(eff_from_match.group(0))[:240], "method": "rule"}

    # 3. "có hiệu lực kể từ ngày ký" (only resolve if issued_date is explicitly known)
    if eff_from is None:
        from_signing = re.search(
            r"(?:có\s+hiệu\s+lực|áp\s+dụng)[^.\n]{0,30}?kể\s+từ\s+ngày\s+ký",
            full_text,
            flags=re.IGNORECASE,
        )
        if from_signing:
            resolved_issued = _parse_valid_iso_date(issued_date)
            if resolved_issued:
                eff_from = date.fromisoformat(resolved_issued)
                evidence["effective_from"] = {
                    "excerpt": _clean_line(from_signing.group(0))[:240],
                    "method": "rule_from_issued_date",
                }
            else:
                evidence["validity_note"] = {"excerpt": _clean_line(from_signing.group(0))[:240], "method": "rule"}

    # 4. Independent "hết hiệu lực ngày ..." / "áp dụng đến hết ngày ..."
    eff_to_match = re.search(
        r"(?:hết\s+hiệu\s+lực|hết\s+hạn|đến\s+hết\s+ngày|hiệu\s+lực\s+đến(?:\s+hết)?\s+ngày|"
        r"áp\s+dụng\s+đến(?:\s+hết)?\s+ngày|thực\s+hiện\s+đến(?:\s+hết)?\s+ngày)\s*" + _DATE_RE_DMY,
        full_text,
        flags=re.IGNORECASE,
    )
    if eff_to_match:
        eff_to = _parse_dmy_tuple(eff_to_match.group(1), eff_to_match.group(2), eff_to_match.group(3))
        if eff_to:
            evidence["effective_to"] = {"excerpt": _clean_line(eff_to_match.group(0))[:240], "method": "rule"}

    if eff_from and eff_to:
        if eff_from > eff_to:
            return (
                eff_from.isoformat(),
                eff_to.isoformat(),
                f"Xung đột khoảng ngày: {eff_from.strftime('%d/%m/%Y')} > {eff_to.strftime('%d/%m/%Y')}",
                "CONFLICT",
                evidence,
            )
        suffix = f" ({period_note})" if period_note else ""
        return (
            eff_from.isoformat(),
            eff_to.isoformat(),
            f"{eff_from.strftime('%d/%m/%Y')} – {eff_to.strftime('%d/%m/%Y')}{suffix}",
            "BOUNDED",
            evidence,
        )

    if eff_from and not eff_to:
        suffix = f" ({period_note})" if period_note else ""
        return (
            eff_from.isoformat(),
            None,
            f"Hiệu lực từ {eff_from.strftime('%d/%m/%Y')}{suffix}",
            "START_ONLY",
            evidence,
        )

    if eff_to and not eff_from:
        suffix = f" ({period_note})" if period_note else ""
        return (
            None,
            eff_to.isoformat(),
            f"Đến hết {eff_to.strftime('%d/%m/%Y')}{suffix}",
            "BOUNDED",
            evidence,
        )

    # 5. Explicitly confirmed unlimited / permanent phrasing (NOT missing dates!)
    no_exp_match = re.search(
        r"(?:không\s+thời\s+hạn|vô\s+thời\s+hạn|hiệu\s+lực\s+lâu\s+dài|cho\s+đến\s+khi\s+có\s+văn\s+bản\s+thay\s+thế)",
        full_text,
        flags=re.IGNORECASE,
    )
    if no_exp_match:
        snippet = _clean_line(no_exp_match.group(0))[:240]
        evidence["validity_mode"] = {"excerpt": snippet, "method": "rule"}
        return None, None, snippet, "CONFIRMED_NO_EXPIRY", evidence

    if period_match:
        return None, None, period_note, "UNKNOWN", {"validity_note": {"excerpt": period_note, "method": "rule"}}

    return None, None, None, "UNKNOWN", evidence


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
    zones = segment_document_zones(full_text)
    header_zone = zones["header_zone"]
    basis_zone = zones["basis_zone"]
    referenced_documents = extract_referenced_documents(basis_zone)

    # STRICT ISOLATION: Extract own document_code & issued_date ONLY from header_ocr_text / header_zone.
    # NEVER pick codes/dates from 'Căn cứ/Theo/Thực hiện' lines!
    header_search_sources = [s for s in (header_ocr_text, header_zone) if s and s.strip()]
    raw_code = None
    issued_date = None
    for src in header_search_sources:
        if not raw_code:
            raw_code = _extract_doc_code_from_text(src)
        if not issued_date:
            issued_date = _extract_issued_date_from_text(src)

    doc_code = _reconcile_code_suffix_with_body(raw_code, header_zone or full_text)
    issuing_body = _extract_issuing_body([header_zone, header_ocr_text])
    title = _extract_official_title(header_zone or header_ocr_text or full_text, filename, sections)
    doc_type = _infer_doc_type(
        header_zone or full_text,
        doc_code,
        title,
        filename,
        secondary_head_text=header_ocr_text,
    )
    # Extract validity dates from body/enforcement/attached zones (exclude basis citations!)
    validity_text = "\n".join(
        part for part in (zones["enforcement_zone"], zones["body_zone"], zones["attached_zone"]) if part
    ) or full_text
    effective_from, effective_to, validity_note, validity_mode, validity_evidence = _extract_validity_dates(
        validity_text,
        issued_date=issued_date,
    )
    milestones = _extract_milestones(full_text)
    signer, recipients = _extract_signer_and_recipients(zones["signature_zone"] or full_text)
    if recipients:
        recipients = re.sub(r"\s*;\s*", "; ", recipients).strip(" ;.,")[:1000] or None
    summary = _build_extractive_summary(title, full_text, sections)

    field_provenance: dict[str, Any] = {}
    if doc_code:
        field_provenance["document_code"] = {
            "value": doc_code,
            "source": "header_annotation_or_ocr" if header_ocr_text else "header_zone_rule",
            "method": "rule",
            "page": 1,
            "confidence": 0.92 if header_ocr_text else 0.88,
            "status": "PROPOSED",
        }
    if issued_date:
        field_provenance["issued_date"] = {
            "value": issued_date,
            "source": "header_annotation_or_ocr" if header_ocr_text else "header_zone_rule",
            "method": "rule",
            "page": 1,
            "confidence": 0.90 if header_ocr_text else 0.85,
            "status": "PROPOSED",
        }
    if issuing_body:
        field_provenance["issuing_body"] = {
            "value": issuing_body,
            "source": "header_zone_rule",
            "method": "rule",
            "page": 1,
            "confidence": 0.82,
            "status": "PROPOSED",
        }
    for key, val in (("effective_from", effective_from), ("effective_to", effective_to)):
        if val is not None:
            ev = validity_evidence.get(key, {})
            field_provenance[key] = {
                "value": val,
                "source": "document_text",
                "evidence_excerpt": ev.get("excerpt"),
                "method": ev.get("method", "rule"),
                "confidence": 0.85,
                "status": "CONFLICT" if validity_mode == "CONFLICT" else "PROPOSED",
            }
    if summary:
        field_provenance["summary"] = {
            "value": summary,
            "source": "extractive_rule",
            "method": "rule",
            "confidence": 0.70,
            "status": "PROPOSED",
        }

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
        "validity_mode": validity_mode,
        "signer": signer,
        "recipients": recipients,
        "referenced_documents": referenced_documents,
        "extracted_milestones": milestones,
        "field_provenance": field_provenance,
        "conflicts": ["Khoảng ngày hiệu lực bị đảo ngược (effective_from > effective_to)."]
        if validity_mode == "CONFLICT"
        else [],
    }


def merge_metadata(
    rule_meta: dict[str, Any],
    llm_meta: dict[str, Any] | None,
    *,
    full_text: str = "",
    existing_doc: dict[str, Any] | None = None,
    manual_locked_fields: list[str] | set[str] | None = None,
    override_manual: bool = False,
) -> dict[str, Any]:
    merged = dict(rule_meta)
    llm = llm_meta or {}
    locked = set(manual_locked_fields or ())
    if existing_doc and not locked and existing_doc.get("manual_locked_fields"):
        locked = set(existing_doc.get("manual_locked_fields") or [])
    provenance: dict[str, Any] = {
        k: dict(v) if isinstance(v, dict) else v
        for k, v in (rule_meta.get("field_provenance") or {}).items()
    }
    conflicts: list[str] = list(rule_meta.get("conflicts") or [])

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
                provenance[text_key] = {
                    "value": val,
                    "source": "llm_suggestion",
                    "method": "llm",
                    "status": "PROPOSED",
                }

        # Ưu tiên mã văn bản đã xác thực từ annotation/rule; nếu LLM khác -> ghi nhận xung đột, không ghi đè im lặng
        rule_code = _normalize_doc_code(merged.get("document_code"))
        if rule_code:
            merged["document_code"] = rule_code
        llm_code = _normalize_doc_code(llm.get("document_code"))
        if llm_code and full_text:
            llm_code = _reconcile_code_suffix_with_body(llm_code, full_text)
        if llm_code and not _has_valid_doc_code(merged.get("document_code")):
            merged["document_code"] = llm_code
            provenance["document_code"] = {
                "value": llm_code,
                "source": "llm_suggestion",
                "method": "llm",
                "status": "PROPOSED",
            }
        elif llm_code and rule_code and _strip_accents(llm_code).upper() != _strip_accents(rule_code).upper():
            conflicts.append(f"Xung đột mã văn bản: rule='{rule_code}', llm='{llm_code}'.")
            provenance["document_code"] = {
                **(provenance.get("document_code") or {}),
                "value": rule_code,
                "conflict_candidate": llm_code,
                "status": "CONFLICT",
                "candidates": [
                    {"value": rule_code, "method": "rule"},
                    {"value": llm_code, "method": "llm"},
                ],
            }

        llm_type = _clean_nullable(llm.get("document_type"))
        if llm_type:
            merged["document_type"] = normalize_document_type(llm_type, fallback=merged.get("document_type", "Khác"))

        # Date fields: detect rule vs LLM conflicts and preserve BOTH candidates instead of overwriting!
        for date_key in ("issued_date", "effective_from", "effective_to"):
            llm_date = _parse_valid_iso_date(llm.get(date_key))
            rule_date = _parse_valid_iso_date(merged.get(date_key))
            if llm_date and rule_date and llm_date != rule_date:
                conflicts.append(f"Xung đột {date_key}: rule='{rule_date}', llm='{llm_date}'.")
                provenance[date_key] = {
                    **(provenance.get(date_key) or {}),
                    "value": rule_date,
                    "conflict_candidate": llm_date,
                    "status": "CONFLICT",
                    "candidates": [
                        {"value": rule_date, "method": "rule"},
                        {"value": llm_date, "method": "llm"},
                    ],
                }
            elif llm_date and not rule_date:
                merged[date_key] = llm_date
                provenance[date_key] = {
                    "value": llm_date,
                    "source": "llm_suggestion",
                    "method": "llm",
                    "status": "PROPOSED",
                }

    if merged.get("issuing_body"):
        if _is_plausible_issuing_body(merged["issuing_body"]):
            merged["issuing_body"] = _smart_title_case_agency(merged["issuing_body"])[:255]
        else:
            merged["issuing_body"] = None
            provenance.pop("issuing_body", None)
    if merged.get("recipients"):
        merged["recipients"] = (
            re.sub(r"\s*;\s*", "; ", str(merged["recipients"])).strip(" ;.,")[:1000] or None
        )

    # NEVER silently erase effective_to to hide inverted date ranges! Mark CONFLICT instead.
    eff_from = _parse_valid_iso_date(merged.get("effective_from"))
    eff_to = _parse_valid_iso_date(merged.get("effective_to"))
    if eff_from and eff_to and eff_from > eff_to:
        merged["validity_mode"] = "CONFLICT"
        msg = f"Khoảng ngày hiệu lực bị đảo ngược ({eff_from} > {eff_to})."
        if msg not in conflicts:
            conflicts.append(msg)
    elif eff_from and eff_to:
        merged["validity_mode"] = "BOUNDED"
    elif eff_to:
        merged["validity_mode"] = "BOUNDED"
    elif eff_from:
        merged["validity_mode"] = "START_ONLY"
    elif rule_meta.get("validity_mode") == "CONFIRMED_NO_EXPIRY":
        merged["validity_mode"] = "CONFIRMED_NO_EXPIRY"
    else:
        merged["validity_mode"] = "UNKNOWN"

    # Protect manually edited / locked fields against silent AI overwrites
    if existing_doc and not override_manual:
        for field_key in locked:
            if field_key not in existing_doc:
                continue
            human_val = existing_doc.get(field_key)
            ai_val = merged.get(field_key)
            if ai_val != human_val:
                if ai_val is not None:
                    conflicts.append(
                        f"Trường đã duyệt '{field_key}' được giữ nguyên ('{human_val}'); gợi ý AI mới là '{ai_val}'."
                    )
                    provenance[field_key] = {
                        **(provenance.get(field_key) or {}),
                        "value": human_val,
                        "conflict_candidate": ai_val,
                        "source": "human_approved",
                        "method": "manual",
                        "status": "APPROVED",
                    }
                merged[field_key] = human_val

        # Re-evaluate validity_mode after restoring locked dates
        eff_from_final = _parse_valid_iso_date(merged.get("effective_from"))
        eff_to_final = _parse_valid_iso_date(merged.get("effective_to"))
        if eff_from_final and eff_to_final and eff_from_final > eff_to_final:
            merged["validity_mode"] = "CONFLICT"
        elif "validity_mode" in locked and existing_doc.get("validity_mode"):
            merged["validity_mode"] = existing_doc["validity_mode"]

    merged["document_type"] = normalize_document_type(merged.get("document_type"), fallback="Khác")
    if not _clean_nullable(merged.get("summary")):
        merged["summary"] = rule_meta.get("summary") or f"Tài liệu {merged['document_type']}: {merged.get('title', '')}."
    merged["field_provenance"] = provenance
    merged["conflicts"] = conflicts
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
    existing_doc: dict[str, Any] | None = None,
    manual_locked_fields: list[str] | set[str] | None = None,
    override_manual: bool = False,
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
                return (
                    merge_metadata(
                        rule_meta,
                        parsed_json,
                        full_text=full_text,
                        existing_doc=existing_doc,
                        manual_locked_fields=manual_locked_fields,
                        override_manual=override_manual,
                    ),
                    True,
                )
    except Exception:
        pass

    return (
        merge_metadata(
            rule_meta,
            None,
            full_text=full_text,
            existing_doc=existing_doc,
            manual_locked_fields=manual_locked_fields,
            override_manual=override_manual,
        ),
        False,
    )
