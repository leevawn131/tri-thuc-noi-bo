from datetime import date, datetime
import re
from typing import Any
import unicodedata
from zoneinfo import ZoneInfo

BUSINESS_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

_CODE_RE = re.compile(
    r"\b(\d{1,5}[A-Za-z]?\s*/\s*[A-ZĐÂĂÊÔƠƯ][A-ZĐÂĂÊÔƠƯ0-9._-]*(?:\s*-\s*[A-ZĐÂĂÊÔƠƯ0-9._-]+)*)\b"
)
_CLAUSE_RE = re.compile(
    r"(?:[dđ]i[eêèéẻẽẹểềếễệ]m\s+(dd|[a-zđ])(?=\b|[).,:;]|$)\s*,?\s*)?"
    r"(?:kho[aảàáãạ]n\s+(\d+)\b\s*,?\s*)?"
    r"(?:[dđ]i[eêèéẻẽẹểềếễệ]u\s+(\d+[a-z]?)\b)",
    flags=re.IGNORECASE,
)
_CLAUSE_TOP_DOWN_RE = re.compile(
    r"\b[dđ]i[eêèéẻẽẹểềếễệ]u\s+(\d+[a-z]?)\b"
    r"(?:\s*[·.,/-]?\s*kho[aảàáãạ]n\s+(\d+)\b)?"
    r"(?:\s*[·.,/-]?\s*[dđ]i[eêèéẻẽẹểềếễệ]m\s+(dd|[a-zđ])(?=\b|[).,:;]|$))?",
    flags=re.IGNORECASE,
)
_DMY_DATE_RE = re.compile(r"(\d{1,2})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{4})")
_DOC_ID_DATE_RE = re.compile(
    r"(?:ban\s+hành|ký|ra|công\s+bố|số[^.\n]{0,25})\s+(?:vào\s+)?ngày\s+(\d{1,2})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{4})",
    flags=re.IGNORECASE,
)
_EFFECTIVE_AS_OF_RE = re.compile(
    r"(?:tính\s+đến(?:\s+ngày)?|tại\s+ngày|vào\s+ngày|áp\s+dụng\s+ngày|thời\s+điểm\s+ngày|còn\s+ngày)\s+(\d{1,2})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{4})",
    flags=re.IGNORECASE,
)
_WHEN = r"(?:ngay nao|khi nao|bao gio|thoi diem nao|ngay bao nhieu)"
_DATE_NOUN = r"(?:^|\b(?:cho biet|tra cuu|va|co) )(?:ngay|thoi diem) "
_DATE_REQUESTS = {
    "issued_date": re.compile(
        rf"\b(?:ban hanh|(?<!dang )(?<!hoc )ky) (?:vao |la )?{_WHEN}\b"
        rf"|{_DATE_NOUN}(?:ban hanh|ky)\b(?! (?:la )?(?:ngay )?\d)"
    ),
    "effective_from": re.compile(
        rf"\b(?<!het )(?<!het han )(?:ap dung|(?:co )?hieu luc|thi hanh) (?:(?:ke )?tu |vao |la )?{_WHEN}\b"
        rf"|{_DATE_NOUN}(?:bat dau )?(?:ap dung|(?:co )?hieu luc)\b(?! (?:la |tu )?(?:ngay )?\d)"
    ),
    "effective_to": re.compile(
        rf"\b(?:het hieu luc|het han (?:ap dung|hieu luc|thi hanh)|(?:co )?hieu luc den) (?:vao |la )?{_WHEN}\b"
        rf"|{_DATE_NOUN}(?:het hieu luc|ket thuc hieu luc)\b(?! (?:la )?(?:ngay )?\d)"
    ),
}
_ASKS_STATUS_RE = re.compile(
    r"\b(?:(?:duoc )?ap dung (?:hay )?chua|(?:co|con) hieu luc (?:hay )?(?:chua|khong)|"
    r"het (?:han|hieu luc) chua|hien con hieu luc)\b"
)
_SUBSTANTIVE_INQUIRY_RE = re.compile(
    r"\b(?:bao nhieu|nhu the nao|the nao|ra sao|la gi|gom nhung gi|quy dinh gi|dieu kien gi"
    r"|muc (?:hoc )?phi|nop may|thi lai may|may (?:lan|ban|ngay|tin chi|phan tram)"
    r"|(?:co duoc|duoc phep|phai|can) [^?.;]{1,60} (?:khong|gi|nao)"
    r"|(?:cho biet|hoi|tra cuu|neu) [^?.;]{0,50}\b(?:muc|hoc phi|dieu kien|quy dinh|noi dung|han nop))\b"
)


def _strip_applicability_spans(text_ascii: str) -> str:
    masked = text_ascii
    for pattern in (*_DATE_REQUESTS.values(), _ASKS_STATUS_RE):
        masked = pattern.sub(" ", masked)
    return " ".join(masked.split())


def strip_accents(text: str) -> str:
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def normalize_code_key(code: str) -> str:
    s = strip_accents(code or "").upper()
    s = re.sub(r"\s*/\s*", "/", s)
    s = re.sub(r"\s*[-–—]\s*", "-", s)
    return re.sub(r"\s+", "", s)


def _safe_date(d: str, m: str, y: str) -> date | None:
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def business_today() -> date:
    return datetime.now(BUSINESS_TZ).date()


def extract_query_codes(question: str) -> list[str]:
    out: list[str] = []
    for m in _CODE_RE.finditer(question or ""):
        nk = normalize_code_key(m.group(1))
        if nk and nk not in out:
            out.append(nk)
    return out


def normalize_point_token(label: str | None) -> str:
    s = unicodedata.normalize("NFC", str(label or "")).strip().lower()
    if not s:
        return ""
    if s in {"đ", "dd"}:
        return "dd"
    return strip_accents(s).lower()


def extract_query_clause_keys(question: str) -> list[str]:
    q_nfc = unicodedata.normalize("NFC", question or "")
    candidates: list[str] = []
    for m in _CLAUSE_RE.finditer(q_nfc):
        parts = []
        if m.group(3):
            parts.append(f"dieu_{m.group(3).lower()}")
        if m.group(2):
            parts.append(f"khoan_{m.group(2)}")
        if m.group(1):
            parts.append(f"diem_{normalize_point_token(m.group(1))}")
        key = ".".join(parts)
        if key and key not in candidates:
            candidates.append(key)
    for m in _CLAUSE_TOP_DOWN_RE.finditer(q_nfc):
        parts = []
        if m.group(1):
            parts.append(f"dieu_{m.group(1).lower()}")
        if m.group(2):
            parts.append(f"khoan_{m.group(2)}")
        if m.group(3):
            parts.append(f"diem_{normalize_point_token(m.group(3))}")
        key = ".".join(parts)
        if key and key not in candidates:
            candidates.append(key)
    # Drop shorter ancestor keys shadowed by a more specific key parsed from the same clause mention.
    return [k for k in candidates if not any(other.startswith(f"{k}.") for other in candidates)]


def split_subqueries(question: str) -> list[str]:
    """Split compound questions (e.g., 'học phí và giới hạn nghỉ là bao nhiêu?') into tracked sub-intents."""
    cleaned = re.sub(
        r"^(?:ngày|vào ngày|tính đến ngày|tại ngày|tính đến)\s+\d{1,2}[/-]\d{1,2}[/-]\d{4}\s*,?\s*",
        "",
        (question or "").strip(),
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\b(?:là bao nhiêu|như thế nào|ra sao|là gì|không|chưa)\s*\?*$", "", cleaned, flags=re.IGNORECASE).strip(" ?.,;")
    parts = [p.strip(" ?.,;") for p in re.split(r"\s+(?:và|với lại|đồng thời|cùng với|còn)\s+|;\s*", cleaned, flags=re.IGNORECASE) if len(p.strip()) >= 5]
    if len(parts) >= 2:
        return parts[:4]
    return [cleaned or question]


def analyze_query(
    question: str,
    explicit_as_of: str | None = None,
    *,
    today: date | None = None,
) -> dict[str, Any]:
    """Analyze Vietnamese legal/policy question intent, dates, codes, clauses, and subqueries.

    Key guarantees:
    - 'Quyết định ký ngày 01/12/2026 đã áp dụng chưa?' -> doc_identifier_date=2026-12-01, as_of_date=today (NOT 2026-12-01!).
    - 'Tính đến ngày 01/03/2025 quy định thế nào?' -> as_of_date=2025-03-01, is_historical=True.
    - Explicit UI date conflicting with explicit question validity date -> date_conflict=True (ask user!).
    - Compare questions return separate compare_dates list.
    """
    ref_today = today or business_today()
    q_text = (question or "").strip()
    q_ascii = " ".join(strip_accents(q_text).lower().split())

    # 1. Explicit UI-chosen as_of
    ui_date: date | None = None
    if explicit_as_of and str(explicit_as_of).strip():
        try:
            ui_date = date.fromisoformat(str(explicit_as_of).strip()[:10])
        except ValueError:
            ui_date = None

    # 2. Distinguish document identifier date ("ban hành/ký ngày ...") from query validity date!
    # Parse identifier and comparison dates on the same normalized string so
    # that spans also line up for mixed ISO and day-first questions.
    date_text = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b", r"\3/\2/\1", q_text)
    doc_id_dates: list[date] = []
    doc_id_spans: list[tuple[int, int]] = []
    for m in _DOC_ID_DATE_RE.finditer(date_text):
        dt = _safe_date(m.group(1), m.group(2), m.group(3))
        if dt:
            doc_id_dates.append(dt)
            doc_id_spans.append((m.start(), m.end()))

    query_as_of_dates: list[date] = []
    for m in _EFFECTIVE_AS_OF_RE.finditer(date_text):
        dt = _safe_date(m.group(1), m.group(2), m.group(3))
        if dt and not any(s <= m.start(1) < e for s, e in doc_id_spans):
            query_as_of_dates.append(dt)

    # Leading standalone "Ngày 15/05/2024 học phí..." or bare date outside doc_id_spans
    all_dates_outside_doc_id: list[date] = []
    for m in _DMY_DATE_RE.finditer(date_text):
        if any(s <= m.start() < e for s, e in doc_id_spans):
            continue
        dt = _safe_date(m.group(1), m.group(2), m.group(3))
        if dt and dt not in all_dates_outside_doc_id:
            all_dates_outside_doc_id.append(dt)

    is_compare = bool(
        re.search(r"\b(?:so sanh|khac nhau|truoc va sau|giua ngay|sau do doi ra sao|thay doi nhu the nao)\b", q_ascii)
    )
    is_change_history = bool(
        re.search(r"\b(?:ban goc|sau do doi|lich su sua doi|da sua doi|thay doi ra sao|sua doi gi)\b", q_ascii)
    )
    # Asking for a metadata field differs from supplying a known date to
    # identify a document or select the rules in force on a given day.
    requested_dates = [field for field, pattern in _DATE_REQUESTS.items() if pattern.search(q_ascii)]
    asks_status = bool(_ASKS_STATUS_RE.search(q_ascii))
    has_applicability_part = bool(asks_status or requested_dates)
    has_substantive_rule_part = bool(
        _SUBSTANTIVE_INQUIRY_RE.search(_strip_applicability_spans(q_ascii))
    )
    subqueries = split_subqueries(q_text)
    subquery_intents: list[str] = []
    for sq in subqueries:
        sq_ascii = " ".join(strip_accents(sq).lower().split())
        if _SUBSTANTIVE_INQUIRY_RE.search(_strip_applicability_spans(sq_ascii)):
            subquery_intents.append("SUBSTANTIVE_RULE")
        elif any(p.search(sq_ascii) for p in _DATE_REQUESTS.values()) or _ASKS_STATUS_RE.search(sq_ascii):
            subquery_intents.append("DOC_APPLICABILITY_CHECK")
        else:
            subquery_intents.append("DOC_APPLICABILITY_CHECK" if has_applicability_part else "SUBSTANTIVE_RULE")
    is_basis = bool(re.search(r"\b(?:can cu|co so phap ly|dua vao van ban nao)\b", q_ascii))
    is_follow_up = bool(
        len(q_text) <= 65
        and re.search(r"\b(?:thi sao|van ban do|con ngay|o tren|dieu do|muc do|nhu vay thi|truong hop do)\b", q_ascii)
    )
    is_event_deadline = bool(re.search(r"\b(?:han nop|lich thi|ngay thi|bao gio het han|thoi han nop)\b", q_ascii))

    compare_dates: list[str] = []
    if is_compare and len(all_dates_outside_doc_id) >= 2:
        compare_dates = [d.isoformat() for d in all_dates_outside_doc_id]

    # Pick authoritative query validity date
    explicit_q_date: date | None = None
    if compare_dates:
        explicit_q_date = date.fromisoformat(max(compare_dates))
    elif query_as_of_dates:
        explicit_q_date = query_as_of_dates[0]
    elif all_dates_outside_doc_id and not is_compare:
        # Standalone date in a query like "Ngày 15/05/2024 học phí là bao nhiêu?"
        explicit_q_date = all_dates_outside_doc_id[0]

    date_conflict = False
    if ui_date is not None and explicit_q_date is not None and ui_date != explicit_q_date:
        date_conflict = True

    if explicit_q_date is not None and not date_conflict:
        resolved_as_of = explicit_q_date
        is_historical = resolved_as_of != ref_today or is_change_history
    elif ui_date is not None:
        resolved_as_of = ui_date
        is_historical = ui_date != ref_today or is_change_history
    else:
        resolved_as_of = ref_today
        is_historical = is_change_history

    codes = extract_query_codes(q_text)
    clauses = extract_query_clause_keys(q_text)

    if is_compare:
        intent = "COMPARE_TIMELINE"
    elif is_change_history:
        intent = "CHANGE_HISTORY"
    elif asks_status or requested_dates:
        intent = "DOC_APPLICABILITY_CHECK"
    elif is_basis:
        intent = "BASIS_QUERY"
    elif is_follow_up:
        intent = "FOLLOW_UP"
    elif is_event_deadline:
        intent = "EVENT_DEADLINE"
    elif explicit_q_date or (ui_date and ui_date != ref_today):
        intent = "AS_OF_RULE"
    elif codes and clauses:
        intent = "VERBATIM_CLAUSE"
    elif codes:
        intent = "EXACT_LOOKUP"
    else:
        intent = "CURRENT_RULE"

    return {
        "intent": intent,
        "as_of_date": resolved_as_of,
        "as_of_iso": resolved_as_of.isoformat(),
        "is_historical": is_historical,
        "explicit_ui_date": ui_date.isoformat() if ui_date else None,
        "explicit_query_date": explicit_q_date.isoformat() if explicit_q_date else None,
        "date_conflict": date_conflict,
        "doc_identifier_dates": [d.isoformat() for d in doc_id_dates],
        "requested_dates": requested_dates,
        "asks_status": asks_status,
        "has_applicability_part": has_applicability_part,
        "has_substantive_rule_part": has_substantive_rule_part,
        "subquery_intents": subquery_intents,
        "compare_dates": compare_dates,
        "codes": codes,
        "clause_keys": clauses,
        "subqueries": subqueries,
    }


def rrf_fuse_candidates(
    lexical_results: list[dict[str, Any]],
    vector_results: list[dict[str, Any]],
    *,
    k: int = 60,
    exact_boost: float = 0.08,
) -> list[dict[str, Any]]:
    """Reciprocal Rank Fusion combining lexical SQL hits and Qdrant vector hits safely.

    Keeps lexical_score, vector_score, and rrf_score strictly separate so incompatible raw scales
    (e.g., lexical 4.5 vs cosine 0.94) never displace valid vector/amendment evidence!
    """
    fused: dict[tuple[str, int, str], dict[str, Any]] = {}

    def _dedup_key(item: dict[str, Any]) -> tuple[str, int, str]:
        did = str(item.get("document_id") or "")
        ver = int(item.get("document_version") or 1)
        anchor = str(item.get("stable_section_id") or item.get("section_id") or item.get("chunk_id") or item.get("location") or "")
        return (did, ver, anchor)

    for rank, item in enumerate(lexical_results, start=1):
        key = _dedup_key(item)
        rrf_score = 1.0 / (k + rank)
        if item.get("exact_match"):
            rrf_score += exact_boost
        lex_val = float(item.get("lexical_score") if item.get("lexical_score") is not None else (item.get("score") or 0.0))
        entry = fused.get(key)
        if entry is None:
            copy_item = dict(item)
            copy_item["rrf_score"] = rrf_score
            copy_item["lexical_score"] = lex_val
            copy_item["vector_score"] = None
            copy_item["score"] = rrf_score
            copy_item["lanes"] = ["lexical"]
            fused[key] = copy_item
        else:
            entry["rrf_score"] += rrf_score
            entry["lexical_score"] = max(float(entry.get("lexical_score") or 0.0), lex_val)
            entry["score"] = entry["rrf_score"]
            if "lexical" not in entry["lanes"]:
                entry["lanes"].append("lexical")
            if item.get("exact_match"):
                entry["exact_match"] = True

    for rank, item in enumerate(vector_results, start=1):
        key = _dedup_key(item)
        rrf_score = 1.0 / (k + rank)
        vec_val = float(item.get("vector_score") if item.get("vector_score") is not None else (item.get("score") or 0.0))
        entry = fused.get(key)
        if entry is None:
            copy_item = dict(item)
            copy_item["rrf_score"] = rrf_score
            copy_item["vector_score"] = vec_val
            copy_item["lexical_score"] = None
            copy_item["score"] = rrf_score
            copy_item["lanes"] = ["vector"]
            fused[key] = copy_item
        else:
            entry["rrf_score"] += rrf_score
            entry["vector_score"] = max(
                float(entry["vector_score"]) if entry.get("vector_score") is not None else vec_val,
                vec_val,
            )
            entry["score"] = entry["rrf_score"]
            if "vector" not in entry["lanes"]:
                entry["lanes"].append("vector")

    ranked = sorted(
        fused.values(),
        key=lambda x: (
            -(1 if x.get("exact_match") else 0),
            -float(x.get("rrf_score") or 0.0),
            -float(x.get("vector_score") or 0.0),
        ),
    )
    return ranked
