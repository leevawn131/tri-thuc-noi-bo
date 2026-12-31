from collections import Counter
import hashlib
import re
from typing import Any
import unicodedata
import uuid

_OCR_ARTICLE_RE = re.compile(
    r"^\s*(?:Đ|D)\s*i\s*[ềèẻẽẹe]\s*u\s+(\d+[a-zA-Z]?)\s*[.:–—-]?\s*(.*)$",
    flags=re.IGNORECASE,
)
_PART_RE = re.compile(r"^\s*Phần\s+(?:thứ\s+)?([IVXLC0-9]+|[a-zà-ỹ]+)\s*[.:–—-]?\s*(.*)$", flags=re.IGNORECASE)
_CHAPTER_RE = re.compile(r"^\s*Ch[ươuo]ng\s+([IVXLC0-9]+)\s*[.:–—-]?\s*(.*)$", flags=re.IGNORECASE)
_SECTION_RE = re.compile(r"^\s*M[ụu]c\s+(\d+|[IVXLC]+)\s*[.:–—-]?\s*(.*)$", flags=re.IGNORECASE)
_APPENDIX_RE = re.compile(r"^\s*Ph[ụu]\s+l[ụu]c\s*([IVXLC0-9A-Z]+)?\s*[.:–—-]?\s*(.*)$", flags=re.IGNORECASE)
_ATTACHED_REG_RE = re.compile(
    r"^\s*(QUY\s+CH[ẾÊ]|QUY\s+Đ[ỊI]NH|N[ỘO]I\s+QUY)\b.*(?:k[èe]m\s+theo|ban\s+h[àa]nh\s+k[èe]m)?",
    flags=re.IGNORECASE,
)
_CLAUSE_RE = re.compile(r"^\s*(\d+)\.\s+(.*)$")
_POINT_RE = re.compile(r"^\s*([a-zđ])\)\s+(.*)$", flags=re.IGNORECASE)

_SPORT_HEADER_RE = re.compile(
    r"^\s*(?:[IVXLC]+\.\s*|\d+[.)]\s*)?M[ôo]n(?:\s+thi)?\s*[:–—-]?\s*"
    r"(Cầu lông|Bóng chuyền|Bóng bàn|Bóng đá|Kéo co|Cờ vua|Cờ tướng|Điền kinh|Pickleball|Bơi lội|Tennis|Quần vợt)\b",
    flags=re.IGNORECASE,
)

_PAGE_NUM_ONLY_RE = re.compile(
    r"^\s*(?:[-–—*\[\(]?\s*\d{1,4}\s*[-–—*\]\)]?|trang\s+\d{1,4}(?:\s*/\s*\d{1,4})?|page\s+\d{1,4})\s*$",
    flags=re.IGNORECASE,
)
_TABLE_COL_HEADER_RE = re.compile(
    r"^\s*(?:STT|TT|Số\s*TT)\b(?:\s*[|;\t]\s*|\s{2,}|\s+(?:Họ\s+và\s+tên|Tên|Đơn\s+vị|Nội\s+dung|Môn|Giải|Mã|Ghi\s+chú))",
    flags=re.IGNORECASE,
)
_INLINE_AMEND_REF_RE = re.compile(
    r"^(?:sửa\s+đổi|bổ\s+sung|bãi\s+bỏ|thay\s+thế|đính\s+chính|căn\s+cứ|theo\s+quy\s+định|dựa\s+vào)\b[^.\n]{0,40}\b(?:điều|khoản|điểm)\s+\d+",
    flags=re.IGNORECASE,
)
_PRIZE_TABLE_ROW_RE = re.compile(
    r"^\s*\d+\s+[A-ZÀ-Ỹa-zà-ỹ][^.\n]{0,70}\b(?:Nhất|Nhì|Ba|Khuyến\s+khích|HCB|HCV|HCĐ|Đội\s+số\s+\d+)\b",
    flags=re.IGNORECASE,
)
_PRICE_OR_DATE_ONLY_RE = re.compile(
    r"^\s*(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,3}(?:[.,]\d{3})+\s*(?:đồng|vnđ|vnd)?(?:/[a-zà-ỹ\s]+)?|\d+(?:[.,]\d+)?\s*%)\s*$",
    flags=re.IGNORECASE,
)
_PERSON_ROW_RE = re.compile(
    r"^\s*\d{1,3}[.)]?\s+[A-ZĐÂĂÊÔƠƯ][a-zà-ỹđ]+(?:\s+[A-ZĐÂĂÊÔƠƯ][a-zà-ỹđ]+){1,4}\s*(?:[|;]|Khoa|Phòng|Viện|Trường|Lớp|Đội)\b"
)


def strip_accents(text: str) -> str:
    if not text:
        return ""
    replaced = text.replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFD", replaced)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


def normalize_point_token(label: str | None) -> str:
    s = unicodedata.normalize("NFC", str(label or "")).strip().lower()
    if not s:
        return ""
    if s in {"đ", "dd"}:
        return "dd"
    return strip_accents(s).lower()


def normalize_doc_code_key(code: str | None) -> str:
    """Canonical ASCII uppercase code for relation lookup (preserves digits, slashes, dashes)."""
    if not code:
        return ""
    s = strip_accents(str(code)).upper()
    s = re.sub(r"^(?:SO\s*HIEU|SO|MA\s*VAN\s*BAN|MA\s*SO)\s*[:.]?\s*", "", s).strip()
    s = re.sub(r"\s*/\s*", "/", s)
    s = re.sub(r"\s*[-–—]\s*", "-", s)
    s = re.sub(r"\s+", "", s)
    return s.rstrip(".,;:!?)”]\"'…")


def normalize_clause_key_from_path(text: str | None) -> str:
    """Build canonical clause key like 'dieu_4.khoan_2.diem_a' or 'dieu_4.khoan_2.diem_dd'."""
    if not text:
        return ""
    raw_nfc = unicodedata.normalize("NFC", str(text)).lower()
    raw = strip_accents(raw_nfc).lower()
    parts: list[str] = []
    m_app = re.search(r"phu\s+luc\s*([ivxlc0-9a-z]+)?", raw)
    if m_app and not re.search(r"dieu\s+\d+", raw):
        lbl = (m_app.group(1) or "1").strip()
        return f"phu_luc_{lbl}"
    m_art = re.search(r"d\s*i\s*e\s*u\s+(\d+[a-z]?)", raw)
    if m_art:
        parts.append(f"dieu_{m_art.group(1)}")
    m_cls = re.search(r"khoan\s+(\d+)", raw)
    if m_cls:
        parts.append(f"khoan_{m_cls.group(1)}")
    m_pt = re.search(r"\b[dđ]i[eêèéẻẽẹểềếễệ]m\s+(dd|[a-zđ])(?=\b|[).,:;]|$)", raw_nfc)
    if m_pt:
        parts.append(f"diem_{normalize_point_token(m_pt.group(1))}")
    if parts:
        return ".".join(parts)
    m_sec = re.search(r"muc\s+([ivxlc0-9]+)", raw)
    if m_sec:
        return f"muc_{m_sec.group(1)}"
    m_ch = re.search(r"chuong\s+([ivxlc0-9]+)", raw)
    if m_ch:
        return f"chuong_{m_ch.group(1)}"
    return ""


def _short_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:12]


def detect_repeated_margin_lines(pages: list[tuple[int, str, Any]]) -> set[str]:
    """Identify header/footer lines repeated across >=2 pages so they are never picked as headings."""
    if len(pages) < 2:
        return set()
    counts: Counter[str] = Counter()
    for _, raw_text, _ in pages:
        lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]
        if not lines:
            continue
        margins = set(lines[:2] + lines[-2:])
        for ln in margins:
            norm = re.sub(r"\d+", "#", re.sub(r"\s+", " ", ln.lower())).strip()
            if norm and len(norm) <= 120:
                counts[norm] += 1
    return {norm for norm, cnt in counts.items() if cnt >= 2}


def _margin_norm(line: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", (line or "").lower())).strip()


def is_table_like_text(text: str) -> bool:
    """Detect tab/pipe/prize-row/column-header tabular blocks."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return False
    pipe_lines = sum(1 for ln in lines if ln.count("|") >= 2 or ln.count("\t") >= 2)
    if pipe_lines >= 2 or (lines and _TABLE_COL_HEADER_RE.match(lines[0])):
        return True
    prize_lines = sum(1 for ln in lines if _PRIZE_TABLE_ROW_RE.match(ln))
    if prize_lines >= 1 and len(lines) >= 1:
        return True
    person_lines = sum(1 for ln in lines if _PERSON_ROW_RE.match(ln))
    if person_lines >= 2:
        return True
    return False


def is_valid_section_heading(line: str, repeated_margins: set[str] | None = None) -> bool:
    """Strict guard preventing page numbers, table rows, column headers, and inline refs as headings."""
    s = re.sub(r"\s+", " ", (line or "").lstrip("# ").strip())
    if not s or len(s) < 3 or len(s) > 130:
        return False
    if repeated_margins and _margin_norm(s) in repeated_margins:
        return False
    if _PAGE_NUM_ONLY_RE.match(s):
        return False
    if _PRICE_OR_DATE_ONLY_RE.match(s):
        return False
    if _TABLE_COL_HEADER_RE.match(s):
        return False
    if _PRIZE_TABLE_ROW_RE.match(s):
        return False
    if _PERSON_ROW_RE.match(s):
        return False
    if _INLINE_AMEND_REF_RE.match(s):
        return False
    if s.count("|") >= 2 or s.count("\t") >= 2:
        return False
    # Reject sentences that just describe a tabular record with mostly digits/punctuation
    alpha_chars = sum(1 for ch in s if ch.isalpha())
    if alpha_chars < 3:
        return False
    if s.endswith(".") and len(s) > 85 and not _OCR_ARTICLE_RE.match(s):
        return False
    return True


def detect_unambiguous_sport_group(text: str) -> str | None:
    """Return sport label ONLY when explicitly stated as a section/header line (never guess)."""
    for raw_ln in (text or "").splitlines()[:5]:
        ln = raw_ln.strip()
        m = _SPORT_HEADER_RE.match(ln)
        if m:
            return m.group(1).strip()
    return None


def derive_safe_display_heading(
    raw_heading: str | None,
    content: str | None,
    *,
    page_number: int | None = None,
    section_index: int = 1,
    source_kind: str = "EXTRACTED_TEXT",
    repeated_margins: set[str] | None = None,
) -> tuple[str, bool]:
    """Return (display_heading, structure_needs_review).

    Safe for legacy UI display without modifying original heading or chunk_hash!
    """
    pg = page_number or 1
    candidate = re.sub(r"\s+", " ", (raw_heading or "").strip())
    if (
        candidate
        and not candidate.lower().startswith(("nội dung trang", "mục nội dung"))
        and is_valid_section_heading(candidate, repeated_margins)
    ):
        return candidate, False

    sport = detect_unambiguous_sport_group(content or "")
    body_is_table = source_kind == "TABLE_ROW" or is_table_like_text(content or "")
    if body_is_table:
        has_prize = bool(
            re.search(r"\b(?:giải\s+thể\s+thao|nhất|nhì|ba|khuyến\s+khích|đơn\s+nam|đơn\s+nữ|đôi\s+nam)\b", content or "", flags=re.IGNORECASE)
        )
        prefix = "Bảng kết quả" if has_prize else "Bảng dữ liệu"
        if sport:
            return f"{prefix} ({sport}) · Trang {pg}", False
        return f"{prefix} · Trang {pg}", True

    if candidate and _PAGE_NUM_ONLY_RE.match(candidate):
        return f"Nội dung tiếp theo · Trang {pg}", False
    if candidate and (
        _PRIZE_TABLE_ROW_RE.match(candidate)
        or _TABLE_COL_HEADER_RE.match(candidate)
        or _PERSON_ROW_RE.match(candidate)
    ):
        if sport:
            return f"Bảng kết quả ({sport}) · Trang {pg}", False
        return f"Bảng dữ liệu · Trang {pg}", True

    if candidate and candidate.lower().startswith(("nội dung trang", "mục nội dung")):
        return f"Nội dung tiếp theo · Trang {pg}" if pg > 1 else f"Nội dung · Trang {pg} (Mục {section_index})", False

    if pg > 1:
        return f"Nội dung tiếp theo · Trang {pg}", False
    return f"Nội dung · Trang {pg} (Mục {section_index})", False


def _match_heading_node(line: str) -> tuple[str, str, str] | None:
    """Classify a single line as a structural heading -> (node_type, ordinal_label, rest_title)."""
    s = re.sub(r"\s+", " ", (line or "").lstrip("# ").strip())
    if not s:
        return None
    if _INLINE_AMEND_REF_RE.match(s):
        return None
    if _PRIZE_TABLE_ROW_RE.match(s) or _TABLE_COL_HEADER_RE.match(s):
        return None

    m = _OCR_ARTICLE_RE.match(s)
    if m:
        ord_lbl = f"Điều {m.group(1)}"
        rest = (m.group(2) or "").strip()
        # Reject inline sentences like "Điều 5 của Quyết định số 100 bị bãi bỏ." if too long without colon
        if rest and len(rest) > 130 and "." not in rest[:60]:
            return None
        return "ARTICLE", ord_lbl, rest

    m = _APPENDIX_RE.match(s)
    if m and len(s) <= 130:
        ord_lbl = f"Phụ lục {m.group(1).upper()}" if m.group(1) else "Phụ lục"
        return "APPENDIX", ord_lbl, (m.group(2) or "").strip()

    m = _CHAPTER_RE.match(s)
    if m and len(s) <= 130:
        return "CHAPTER", f"Chương {m.group(1).upper()}", (m.group(2) or "").strip()

    m = _PART_RE.match(s)
    if m and len(s) <= 130:
        return "PART", f"Phần {m.group(1)}", (m.group(2) or "").strip()

    m = _SECTION_RE.match(s)
    if m and len(s) <= 130:
        return "SECTION", f"Mục {m.group(1)}", (m.group(2) or "").strip()

    if len(s) <= 130 and s.isupper() and _ATTACHED_REG_RE.match(s):
        return "ATTACHED_REGULATION", "Quy chế kèm theo", s

    return None


def split_page_into_structured_sections(
    page_text: str,
    page_num: int,
    *,
    source_kind: str = "EXTRACTED_TEXT",
    repeated_margins: set[str] | None = None,
    active_article_heading: str | None = None,
    starting_section_idx: int = 1,
) -> tuple[list[dict[str, Any]], str | None]:
    """Split a page into clean sections while carrying open parent article across pages."""
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in (page_text or "").replace("\r\n", "\n").splitlines()]
    # Drop pure repeated margin lines from heading selection while retaining body text lines
    non_empty = [ln for ln in lines if ln]
    if not non_empty:
        return [], active_article_heading

    # Strip lone page-number line at very top or bottom when determining headings
    body_lines: list[str] = []
    for idx, ln in enumerate(non_empty):
        is_edge = idx == 0 or idx == len(non_empty) - 1
        if is_edge and _PAGE_NUM_ONLY_RE.match(ln):
            continue
        if is_edge and repeated_margins and _margin_norm(ln) in repeated_margins:
            continue
        body_lines.append(ln)
    if not body_lines:
        body_lines = non_empty

    # Group lines into blocks whenever a valid structural heading appears
    blocks: list[tuple[str | None, list[str], bool]] = []
    cur_heading: str | None = None
    cur_lines: list[str] = []
    cur_is_continuation = False

    for ln in body_lines:
        matched = _match_heading_node(ln)
        if matched is not None:
            if cur_lines:
                blocks.append((cur_heading, cur_lines, cur_is_continuation))
            n_type, ord_lbl, rest = matched
            cur_heading = f"{ord_lbl}. {rest}".rstrip(". ") if rest else ord_lbl
            cur_lines = []
            cur_is_continuation = False
            if n_type == "ARTICLE":
                active_article_heading = cur_heading
            elif n_type in {"APPENDIX", "ATTACHED_REGULATION", "CHAPTER", "PART"}:
                active_article_heading = None
        else:
            cur_lines.append(ln)

    if cur_lines or cur_heading:
        blocks.append((cur_heading, cur_lines, cur_is_continuation))

    sections: list[dict[str, Any]] = []
    sec_idx = starting_section_idx
    for raw_h, b_lines, _ in blocks:
        body = "\n".join(b_lines).strip()
        if not body and not raw_h:
            continue
        if not body:
            body = raw_h or ""

        # If page begins with continuation text inside an open parent article from previous page
        effective_heading = raw_h
        is_table = is_table_like_text(body)
        effective_kind = "TABLE_ROW" if (is_table and source_kind == "EXTRACTED_TEXT") else source_kind

        if effective_heading is None:
            first_ln = b_lines[0] if b_lines else ""
            if (
                len(b_lines) >= 2
                and is_valid_section_heading(first_ln, repeated_margins)
                and first_ln.isupper()
                and not is_table
            ):
                effective_heading = first_ln
                body = "\n".join(b_lines[1:]).strip()
            elif active_article_heading and not is_table:
                effective_heading = f"{active_article_heading} (tiếp theo · Trang {page_num})"
            else:
                effective_heading, _ = derive_safe_display_heading(
                    None,
                    body,
                    page_number=page_num,
                    section_index=sec_idx,
                    source_kind=effective_kind,
                    repeated_margins=repeated_margins,
                )

        display_h, needs_review = derive_safe_display_heading(
            effective_heading,
            body,
            page_number=page_num,
            section_index=sec_idx,
            source_kind=effective_kind,
            repeated_margins=repeated_margins,
        )
        ch_hash = hashlib.sha256(f"{effective_heading}\n{body}".encode("utf-8")).hexdigest()
        sections.append(
            {
                "location": f"Trang {page_num} · Mục {sec_idx}",
                "heading": effective_heading,
                "display_heading": display_h,
                "content": body,
                "source_kind": effective_kind,
                "page_number": page_num,
                "page_end": page_num,
                "parent_context": active_article_heading if (raw_h is None and active_article_heading and not is_table) else None,
                "structure_needs_review": needs_review,
                "content_hash": ch_hash,
            }
        )
        sec_idx += 1

    return sections, active_article_heading


def build_logical_structure_nodes(
    document_id: str,
    version_number: int,
    sections: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Derive logical clause hierarchy (Phần -> Chương -> Mục -> Điều -> Khoản -> Điểm, Phụ lục, Bảng).

    Stores stable_node_id & norm_clause_key separate from content hashes so amendments stay anchored.
    """
    nodes: list[dict[str, Any]] = []
    parent_stack: dict[str, str | None] = {
        "PART": None,
        "CHAPTER": None,
        "SECTION": None,
        "ATTACHED_REGULATION": None,
        "APPENDIX": None,
        "ARTICLE": None,
        "CLAUSE": None,
    }
    article_node_by_key: dict[str, dict[str, Any]] = {}
    node_order = 1

    def _current_parent(level: str) -> str | None:
        hierarchy = ["ATTACHED_REGULATION", "APPENDIX", "PART", "CHAPTER", "SECTION", "ARTICLE", "CLAUSE"]
        if level not in hierarchy:
            return parent_stack.get("ARTICLE") or parent_stack.get("APPENDIX") or parent_stack.get("SECTION") or parent_stack.get("CHAPTER")
        pos = hierarchy.index(level)
        for prev_lvl in reversed(hierarchy[:pos]):
            if parent_stack.get(prev_lvl):
                return parent_stack[prev_lvl]
        return None

    def _add_node(
        *,
        node_type: str,
        ordinal_label: str | None,
        clause_path: str,
        norm_clause_key: str,
        raw_heading: str | None,
        display_label: str,
        stable_section_id: str | None,
        char_start: int | None,
        char_end: int | None,
        page_start: int | None,
        page_end: int | None,
        parent_id: str | None,
        confidence: float = 0.95,
    ) -> dict[str, Any]:
        nonlocal node_order
        key_seed = norm_clause_key or f"{node_type.lower()}_{node_order}"
        stable_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"knowdesk-node:{document_id}:{key_seed}:{node_order}"))
        node = {
            "stable_node_id": stable_id,
            "parent_stable_node_id": parent_id,
            "node_type": node_type,
            "ordinal_label": ordinal_label,
            "clause_path": clause_path,
            "norm_clause_key": norm_clause_key or key_seed,
            "raw_heading": raw_heading,
            "display_label": display_label,
            "stable_section_id": stable_section_id,
            "char_start": char_start,
            "char_end": char_end,
            "page_start": page_start,
            "page_end": page_end,
            "node_order": node_order,
            "source_method": "rule",
            "confidence": confidence,
        }
        nodes.append(node)
        node_order += 1
        return node

    for sec_idx, sec in enumerate(sections, start=1):
        sec_id = str(sec.get("stable_section_id") or sec.get("id") or f"sec-{sec_idx}")
        heading = (sec.get("heading") or "").strip()
        disp_h = (sec.get("display_heading") or "").strip() or derive_safe_display_heading(
            heading,
            sec.get("content") or "",
            page_number=sec.get("page_number"),
            section_index=sec_idx,
            source_kind=sec.get("source_kind") or "EXTRACTED_TEXT",
        )[0]
        content = sec.get("content") or ""
        pg_start = sec.get("page_number")
        pg_end = sec.get("page_end") or pg_start

        matched = _match_heading_node(heading)
        if matched is not None:
            n_type, ord_lbl, rest = matched
            norm_key = normalize_clause_key_from_path(ord_lbl)
            # Continuation heading for an already open article extends page_end instead of duplicating!
            if n_type == "ARTICLE" and "tiếp theo" in heading.lower() and norm_key in article_node_by_key:
                existing_art = article_node_by_key[norm_key]
                if pg_end and (existing_art["page_end"] is None or pg_end > existing_art["page_end"]):
                    existing_art["page_end"] = pg_end
            else:
                parent_id = _current_parent(n_type)
                node = _add_node(
                    node_type=n_type,
                    ordinal_label=ord_lbl,
                    clause_path=ord_lbl if not rest else f"{ord_lbl}. {rest}",
                    norm_clause_key=norm_key,
                    raw_heading=heading,
                    display_label=disp_h,
                    stable_section_id=sec_id,
                    char_start=0,
                    char_end=len(content),
                    page_start=pg_start,
                    page_end=pg_end,
                    parent_id=parent_id,
                    confidence=0.95,
                )
                parent_stack[n_type] = node["stable_node_id"]
                if n_type == "ARTICLE":
                    article_node_by_key[norm_key] = node
                    parent_stack["CLAUSE"] = None
                elif n_type in {"PART", "CHAPTER", "SECTION", "APPENDIX", "ATTACHED_REGULATION"}:
                    parent_stack["ARTICLE"] = None
                    parent_stack["CLAUSE"] = None
        else:
            is_table = (sec.get("source_kind") == "TABLE_ROW") or is_table_like_text(content)
            n_type = "TABLE" if is_table else "UNNUMBERED"
            parent_id = _current_parent(n_type)
            _add_node(
                node_type=n_type,
                ordinal_label=None,
                clause_path=disp_h,
                norm_clause_key=f"{n_type.lower()}_{sec_idx}",
                raw_heading=heading,
                display_label=disp_h,
                stable_section_id=sec_id,
                char_start=0,
                char_end=len(content),
                page_start=pg_start,
                page_end=pg_end,
                parent_id=parent_id,
                confidence=0.80 if not is_table else 0.75,
            )

        # Parse child Clauses (1., 2.) & Points (a), b), đ)) inside the section body!
        cur_art_key = normalize_clause_key_from_path(heading)
        if not cur_art_key and sec.get("parent_context"):
            cur_art_key = normalize_clause_key_from_path(sec.get("parent_context"))
        art_parent_id = article_node_by_key.get(cur_art_key, {}).get("stable_node_id") if cur_art_key else None
        if art_parent_id and cur_art_key.startswith("dieu_"):
            active_clause_num: str | None = None
            active_clause_id: str | None = None
            active_clause_node: dict[str, Any] | None = None
            active_point_node: dict[str, Any] | None = None
            offset = 0
            for raw_ln in content.splitlines(keepends=True):
                ln_clean = raw_ln.strip()
                ln_end = offset + len(raw_ln)
                m_cls = _CLAUSE_RE.match(ln_clean)
                if m_cls and not _PRIZE_TABLE_ROW_RE.match(ln_clean):
                    active_clause_num = m_cls.group(1)
                    active_point_node = None
                    cls_key = f"{cur_art_key}.khoan_{active_clause_num}"
                    cls_path = f"{cur_art_key.replace('dieu_', 'Điều ')} · Khoản {active_clause_num}"
                    c_node = _add_node(
                        node_type="CLAUSE",
                        ordinal_label=f"Khoản {active_clause_num}",
                        clause_path=cls_path,
                        norm_clause_key=cls_key,
                        raw_heading=ln_clean[:160],
                        display_label=f"Khoản {active_clause_num}",
                        stable_section_id=sec_id,
                        char_start=offset,
                        char_end=ln_end,
                        page_start=pg_start,
                        page_end=pg_end,
                        parent_id=art_parent_id,
                        confidence=0.92,
                    )
                    active_clause_id = c_node["stable_node_id"]
                    active_clause_node = c_node
                else:
                    m_pt = _POINT_RE.match(ln_clean)
                    if m_pt and active_clause_num and active_clause_id:
                        pt_lbl = m_pt.group(1).lower()
                        pt_tok = normalize_point_token(pt_lbl)
                        pt_key = f"{cur_art_key}.khoan_{active_clause_num}.diem_{pt_tok}"
                        pt_path = f"{cur_art_key.replace('dieu_', 'Điều ')} · Khoản {active_clause_num} · Điểm {pt_lbl}"
                        p_node = _add_node(
                            node_type="POINT",
                            ordinal_label=f"Điểm {pt_lbl}",
                            clause_path=pt_path,
                            norm_clause_key=pt_key,
                            raw_heading=ln_clean[:160],
                            display_label=f"Điểm {pt_lbl}",
                            stable_section_id=sec_id,
                            char_start=offset,
                            char_end=ln_end,
                            page_start=pg_start,
                            page_end=pg_end,
                            parent_id=active_clause_id,
                            confidence=0.90,
                        )
                        active_point_node = p_node
                        if active_clause_node is not None:
                            active_clause_node["char_end"] = ln_end
                    else:
                        if active_point_node is not None:
                            active_point_node["char_end"] = ln_end
                        if active_clause_node is not None:
                            active_clause_node["char_end"] = ln_end
                offset = ln_end

    return nodes
