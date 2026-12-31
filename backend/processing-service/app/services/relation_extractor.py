from datetime import date
import hashlib
import re
from typing import Any

from app.services.structure_analyzer import normalize_clause_key_from_path, normalize_doc_code_key

RULE_VERSION = "v1"

_CODE_PATTERN = r"(\d{1,5}[A-Za-z]?\s*/\s*[A-ZĐÂĂÊÔƠƯ][A-ZĐÂĂÊÔƠƯ0-9_-]*(?:\s*-\s*[A-ZĐÂĂÊÔƠƯ0-9_-]+)*(?:\.[A-ZĐÂĂÊÔƠƯ0-9_-]+)*)"
_DATE_TEXT_RE = re.compile(
    r"ng[àa]y\s+(\d{1,2})\s*(?:th[áa]ng\s+(\d{1,2})\s*n[ăa]m\s+(\d{4})|[/-]\s*(\d{1,2})\s*[/-]\s*(\d{4}))",
    flags=re.IGNORECASE,
)
_CLAUSE_REF_RE = re.compile(
    r"(?:điểm\s+([a-zđ])\b\s*,?\s*)?(?:khoản\s+(\d+)\b\s*,?\s*)?(?:Điều\s+(\d+[a-zA-Z]?)\b)",
    flags=re.IGNORECASE,
)
_PHRASE_REPLACE_RE = re.compile(
    r'thay\s+(?:thế\s+)?cụm\s+từ\s+[“"\']([^”"\']+)[”"\']\s+bằng\s+(?:cụm\s+từ\s+)?[“"\']([^”"\']+)[”"\']',
    flags=re.IGNORECASE,
)
_EFF_FROM_RE = re.compile(
    r"(?:có\s+hiệu\s+lực|áp\s+dụng)\s+(?:kể\s+)?từ\s+ngày\s+(\d{1,2})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{4})",
    flags=re.IGNORECASE,
)
_EFF_FROM_VN_RE = re.compile(
    r"(?:có\s+hiệu\s+lực|áp\s+dụng)\s+(?:kể\s+)?từ\s+ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})",
    flags=re.IGNORECASE,
)
_AUDIENCE_RE = re.compile(
    r"(?:áp\s+dụng\s+(?:đối\s+với|cho)|dành\s+cho)\s+([^.;\n]{4,100})",
    flags=re.IGNORECASE,
)
_CONDITION_RE = re.compile(
    r"(?:trường\s+hợp|trừ\s+khi|điều\s+kiện|nếu)\s+([^.;\n]{4,120})",
    flags=re.IGNORECASE,
)


def _ev_hash(text: str) -> str:
    norm = re.sub(r"\s+", " ", (text or "").strip().lower())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _parse_date_from_text(text: str) -> str | None:
    m = _DATE_TEXT_RE.search(text or "")
    if not m:
        return None
    d = int(m.group(1))
    mo = int(m.group(2) or m.group(4))
    y = int(m.group(3) or m.group(5))
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def _parse_effective_from(text: str) -> str | None:
    for pat in (_EFF_FROM_RE, _EFF_FROM_VN_RE):
        m = pat.search(text or "")
        if m:
            try:
                return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
            except ValueError:
                return None
    return None


def _extract_clause_target(snippet: str) -> tuple[str | None, str | None]:
    m = _CLAUSE_REF_RE.search(snippet or "")
    if not m:
        return None, None
    pt, cls_n, art_n = m.group(1), m.group(2), m.group(3)
    parts: list[str] = []
    if art_n:
        parts.append(f"Điều {art_n}")
    if cls_n:
        parts.append(f"Khoản {cls_n}")
    if pt:
        parts.append(f"Điểm {pt.lower()}")
    clause_path = " · ".join(parts)
    norm_key = normalize_clause_key_from_path(clause_path)
    return clause_path or None, norm_key or None


def _split_sentences_with_offsets(text: str) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    offset = 0
    for piece in re.split(r"(?<=[.;\n])\s*", text or ""):
        clean = piece.strip()
        if not clean:
            offset += len(piece)
            continue
        start = (text or "").find(clean, offset)
        if start == -1:
            start = offset
        end = start + len(clean)
        out.append((start, end, clean))
        offset = end
    return out


def _classify_relation_type(sentence: str) -> tuple[str, float, str] | None:
    low = sentence.lower()
    if re.search(r"\b(?:căn\s+cứ|dựa\s+vào)\b", low):
        return "BASIS", 0.90, "DOCUMENT"
    if re.search(r"\btheo\s+quy\s+định\s+tại\b", low):
        return "CITES", 0.85, "DOCUMENT"
    if re.search(r"\bthay\s+(?:thế\s+)?cụm\s+từ\b", low):
        return "REPLACES_PHRASE", 0.88, "PHRASE"
    if re.search(r"\bthay\s+thế\s+(?:toàn\s+bộ|toàn\s+văn)\b", low) or (
        re.search(r"\bthay\s+thế\b", low) and not re.search(r"\b(?:điều|khoản|điểm)\s+(?:[a-zđ]\b|\d+)", low)
    ):
        return "SUPERSEDES", 0.88, "DOCUMENT"
    if re.search(r"\bbãi\s+bỏ\b", low):
        is_clause = bool(re.search(r"\b(?:điểm|khoản|điều)\s+(?:[a-zđ]|\d+)", low)) and "toàn bộ" not in low
        return "REPEALS", 0.88, "CLAUSE" if is_clause else "DOCUMENT"
    if re.search(r"\bsửa\s+đổi\b", low):
        return "AMENDS", 0.88, "CLAUSE" if re.search(r"\b(?:điểm|khoản|điều)\s+", low) else "DOCUMENT"
    if re.search(r"\bbổ\s+sung\b", low):
        return "SUPPLEMENTS", 0.86, "CLAUSE" if re.search(r"\b(?:điểm|khoản|điều)\s+", low) else "DOCUMENT"
    if re.search(r"\bđính\s+chính\b", low):
        return "CORRIGENDUM", 0.84, "CLAUSE" if re.search(r"\b(?:điểm|khoản|điều)\s+", low) else "DOCUMENT"
    if re.search(r"\bgia\s+hạn\b", low):
        return "EXTENDS", 0.82, "DOCUMENT"
    if re.search(r"\btạm\s+ngưng\b|\btạm\s+dừng\b", low):
        return "SUSPENDS", 0.82, "CLAUSE" if re.search(r"\b(?:điểm|khoản|điều)\s+", low) else "DOCUMENT"
    if re.search(r"\bkhôi\s+phục\b", low):
        return "RESTORES", 0.80, "CLAUSE" if re.search(r"\b(?:điểm|khoản|điều)\s+", low) else "DOCUMENT"
    if re.search(r"\bban\s+hành\s+kèm\s+theo\b", low):
        return "ATTACHED_REGULATION", 0.85, "APPENDIX"
    if re.search(r"^\s*phụ\s+lục\b", low):
        return "HAS_APPENDIX", 0.85, "APPENDIX"
    return None


def extract_relations_from_sections(
    sections: list[dict[str, Any]],
    *,
    own_doc_code: str | None = None,
    own_effective_from: str | None = None,
) -> list[dict[str, Any]]:
    """Extract structured, evidence-backed relation proposals from document sections.

    Always emits approval_status='PROPOSED' — human approval is REQUIRED before affecting
    effective legal conclusions!
    """
    own_norm = normalize_doc_code_key(own_doc_code)
    results: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str, str]] = set()

    for sec in sections:
        sec_id = sec.get("stable_section_id") or sec.get("id")
        page = sec.get("page_number") or 1
        text = f"{sec.get('heading', '')}\n{sec.get('content', '')}".strip()
        if not text:
            continue

        # Remember a document-level target code introduced in this section header (e.g., "Sửa đổi Quyết định 100/QĐ-TEST")
        section_default_code: str | None = None
        m_sec_codes = re.findall(_CODE_PATTERN, sec.get("heading") or "")
        for rc in m_sec_codes:
            nk = normalize_doc_code_key(rc)
            if nk and nk != own_norm:
                section_default_code = rc.strip()
                break

        for s_start, s_end, sentence in _split_sentences_with_offsets(text):
            classified = _classify_relation_type(sentence)
            if not classified:
                continue
            rel_type, conf, default_scope = classified

            raw_codes = [m.group(1).strip() for m in re.finditer(_CODE_PATTERN, sentence)]
            # Filter out self-reference on non-attachment relations
            target_codes: list[str] = []
            for rc in raw_codes:
                nk = normalize_doc_code_key(rc)
                if not nk:
                    continue
                if rel_type not in {"ATTACHED_REGULATION", "HAS_APPENDIX"} and own_norm and nk == own_norm:
                    continue
                if rc not in target_codes:
                    target_codes.append(rc)

            if not target_codes and section_default_code and rel_type in {"AMENDS", "SUPPLEMENTS", "REPEALS", "REPLACES_PHRASE", "CORRIGENDUM"}:
                target_codes = [section_default_code]

            if not target_codes and rel_type not in {"ATTACHED_REGULATION", "HAS_APPENDIX"}:
                continue

            if not target_codes:
                # Internal attachment/appendix relation on same document
                ev_h = _ev_hash(sentence)
                key = (rel_type, ev_h, own_norm, "")
                if key not in seen_keys:
                    seen_keys.add(key)
                    results.append(
                        {
                            "source_stable_section_id": sec_id,
                            "source_page": page,
                            "source_char_start": s_start,
                            "source_char_end": s_end,
                            "evidence_excerpt": sentence[:500],
                            "evidence_hash": ev_h,
                            "target_raw_code": own_doc_code,
                            "target_norm_code": own_norm or None,
                            "target_issued_date": None,
                            "target_clause_path": None,
                            "target_norm_clause_key": None,
                            "target_scope": "APPENDIX",
                            "relation_type": rel_type,
                            "replaced_phrase": None,
                            "replacement_text": None,
                            "condition_note": None,
                            "audience_scope": None,
                            "effective_from": own_effective_from,
                            "effective_to": None,
                            "confidence": conf,
                            "extraction_method": "rule",
                            "rule_version": RULE_VERSION,
                        }
                    )
                continue

            # Distinguish action's clause target AFTER the action verb (avoid picking amendment doc's own "Điều 1.")
            verb_split = re.search(
                r"\b(?:sửa\s+đổi|bổ\s+sung|bãi\s+bỏ|thay\s+thế|đính\s+chính|căn\s+cứ|theo\s+quy\s+định\s+tại|tạm\s+ngưng|khôi\s+phục|thay\s+cụm\s+từ)\b",
                sentence,
                flags=re.IGNORECASE,
            )
            action_tail = sentence[verb_split.start() :] if verb_split else sentence
            clause_path, clause_key = (
                _extract_clause_target(action_tail) if default_scope in {"CLAUSE", "PHRASE"} else (None, None)
            )
            target_scope = "PHRASE" if rel_type == "REPLACES_PHRASE" else ("CLAUSE" if clause_key else default_scope)

            replaced_phrase = None
            replacement_text = None
            if rel_type == "REPLACES_PHRASE":
                m_ph = _PHRASE_REPLACE_RE.search(sentence)
                if m_ph:
                    replaced_phrase = m_ph.group(1).strip()
                    replacement_text = m_ph.group(2).strip()
            elif rel_type in {"AMENDS", "SUPPLEMENTS"}:
                m_new = re.search(r"\bthành\s+([^.;\n]{2,300})", action_tail, flags=re.IGNORECASE)
                if m_new:
                    replacement_text = m_new.group(1).strip()

            m_aud = _AUDIENCE_RE.search(sentence)
            m_cond = _CONDITION_RE.search(sentence)
            eff_from = _parse_effective_from(sentence) or (
                own_effective_from if rel_type not in {"BASIS", "CITES"} else None
            )
            target_date = _parse_date_from_text(sentence) if rel_type in {"BASIS", "CITES", "SUPERSEDES", "AMENDS", "REPEALS"} else None

            ev_h = _ev_hash(sentence)
            for rc in target_codes:
                norm_code = normalize_doc_code_key(rc)
                key = (rel_type, ev_h, norm_code, clause_key or "")
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                results.append(
                    {
                        "source_stable_section_id": sec_id,
                        "source_page": page,
                        "source_char_start": s_start,
                        "source_char_end": s_end,
                        "evidence_excerpt": sentence[:500],
                        "evidence_hash": ev_h,
                        "target_raw_code": rc,
                        "target_norm_code": norm_code,
                        "target_issued_date": target_date,
                        "target_clause_path": clause_path,
                        "target_norm_clause_key": clause_key,
                        "target_scope": target_scope,
                        "relation_type": rel_type,
                        "replaced_phrase": replaced_phrase,
                        "replacement_text": replacement_text,
                        "condition_note": m_cond.group(0).strip()[:240] if m_cond else None,
                        "audience_scope": m_aud.group(1).strip()[:160] if m_aud else None,
                        "effective_from": eff_from,
                        "effective_to": None,
                        "confidence": conf,
                        "extraction_method": "rule",
                        "rule_version": RULE_VERSION,
                    }
                )

    return results
