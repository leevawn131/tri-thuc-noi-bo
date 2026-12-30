from collections import deque
import hashlib
import re
from typing import Any
import unicodedata

EFFECTIVE_IMPACT_TYPES = frozenset(
    {"AMENDS", "SUPPLEMENTS", "REPEALS", "SUPERSEDES", "REPLACES_PHRASE", "CORRIGENDUM", "EXTENDS", "SUSPENDS", "RESTORES"}
)


def strip_accents(text: str) -> str:
    if not text:
        return ""
    replaced = text.replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFD", replaced)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


def normalize_doc_code_key(code: str | None) -> str:
    if not code:
        return ""
    s = strip_accents(str(code)).upper()
    s = re.sub(r"^(?:SO\s*HIEU|SO|MA\s*VAN\s*BAN|MA\s*SO)\s*[:.]?\s*", "", s).strip()
    s = re.sub(r"\s*/\s*", "/", s)
    s = re.sub(r"\s*[-–—]\s*", "-", s)
    s = re.sub(r"\s+", "", s)
    return s.rstrip(".,;:!?)”]\"'…")


def normalize_clause_key(text: str | None) -> str:
    if not text:
        return ""
    raw = strip_accents(str(text)).lower()
    parts: list[str] = []
    m_app = re.search(r"phu\s+luc\s*([ivxlc0-9a-z]+)?", raw)
    if m_app and not re.search(r"dieu\s+\d+", raw):
        return f"phu_luc_{(m_app.group(1) or '1').strip()}"
    m_art = re.search(r"d\s*i\s*e\s*u\s+(\d+[a-z]?)", raw)
    if m_art:
        parts.append(f"dieu_{m_art.group(1)}")
    m_cls = re.search(r"khoan\s+(\d+)", raw)
    if m_cls:
        parts.append(f"khoan_{m_cls.group(1)}")
    m_pt = re.search(r"diem\s+([a-z])(?:\b|\)|\.|,)", raw)
    if m_pt:
        parts.append(f"diem_{m_pt.group(1)}")
    return ".".join(parts)


def evidence_hash(text: str) -> str:
    norm = re.sub(r"\s+", " ", (text or "").strip().lower())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def detect_supersede_cycle(
    edges: list[dict[str, Any]],
    source_doc_id: str,
    target_doc_id: str,
) -> bool:
    """Return True if adding source_doc_id -> target_doc_id creates a SUPERSEDES cycle."""
    if not source_doc_id or not target_doc_id:
        return False
    if source_doc_id == target_doc_id:
        return True
    adj: dict[str, list[str]] = {}
    for e in edges:
        if e.get("relation_type") != "SUPERSEDES":
            continue
        if e.get("approval_status") == "REJECTED":
            continue
        src = e.get("source_document_id")
        tgt = e.get("target_document_id")
        if src and tgt:
            adj.setdefault(src, []).append(tgt)
    # Check if source_doc_id is reachable from target_doc_id
    visited = set()
    q: deque[str] = deque([target_doc_id])
    while q:
        cur = q.popleft()
        if cur == source_doc_id:
            return True
        if cur in visited:
            continue
        visited.add(cur)
        for nxt in adj.get(cur, []):
            q.append(nxt)
    return False


def resolve_relation_target(
    relation: dict[str, Any],
    all_docs: list[dict[str, Any]],
    *,
    existing_edges: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Match a relation's target_raw_code/date/issuing_body against known documents.

    0 matches -> UNRESOLVED
    1 match   -> RESOLVED (unless SUPERSEDES cycle)
    >=2       -> AMBIGUOUS with candidate_target_ids
    """
    raw_code = relation.get("target_raw_code")
    norm_code = relation.get("target_norm_code") or normalize_doc_code_key(raw_code)
    source_id = relation.get("source_document_id")
    rel_type = relation.get("relation_type")

    if rel_type in {"ATTACHED_REGULATION", "HAS_APPENDIX"} and (not norm_code or norm_code == normalize_doc_code_key(
        next((d.get("document_code") for d in all_docs if d["id"] == source_id), "")
    )):
        return {
            "target_document_id": source_id,
            "target_norm_code": norm_code or None,
            "resolution_status": "RESOLVED",
            "candidate_target_ids": [],
        }

    if not norm_code:
        return {
            "target_document_id": None,
            "target_norm_code": None,
            "resolution_status": "UNRESOLVED",
            "candidate_target_ids": [],
        }

    matches = [
        d for d in all_docs
        if d["id"] != source_id and normalize_doc_code_key(d.get("document_code")) == norm_code
    ]

    # Disambiguate by target_issued_date if supplied
    target_date = str(relation.get("target_issued_date") or "")[:10]
    if len(matches) > 1 and target_date:
        by_date = [d for d in matches if str(d.get("issued_date") or "")[:10] == target_date]
        if by_date:
            matches = by_date

    # Disambiguate by issuing_body if supplied
    target_body = strip_accents(relation.get("target_issuing_body") or "").lower().strip()
    if len(matches) > 1 and target_body:
        by_body = [
            d for d in matches
            if target_body in strip_accents(d.get("issuing_body") or "").lower()
        ]
        if by_body:
            matches = by_body

    if not matches:
        return {
            "target_document_id": None,
            "target_norm_code": norm_code,
            "resolution_status": "UNRESOLVED",
            "candidate_target_ids": [],
        }

    if len(matches) > 1:
        return {
            "target_document_id": None,
            "target_norm_code": norm_code,
            "resolution_status": "AMBIGUOUS",
            "candidate_target_ids": [d["id"] for d in matches],
        }

    target_id = matches[0]["id"]
    if rel_type == "SUPERSEDES" and existing_edges and detect_supersede_cycle(existing_edges, source_id, target_id):
        return {
            "target_document_id": None,
            "target_norm_code": norm_code,
            "resolution_status": "AMBIGUOUS",
            "candidate_target_ids": [target_id],
        }

    return {
        "target_document_id": target_id,
        "target_norm_code": norm_code,
        "resolution_status": "RESOLVED",
        "candidate_target_ids": [],
    }


def filter_relations_for_user(
    relations: list[dict[str, Any]],
    docs_by_id: dict[str, dict[str, Any]],
    allowed_scopes: set[str],
    user_role: str,
) -> list[dict[str, Any]]:
    """Enforce RBAC on BOTH ends of every relation (never leak restricted doc existence or counts!)."""
    visible: list[dict[str, Any]] = []
    is_employee = (user_role or "").upper() == "EMPLOYEE"

    for rel in relations:
        if is_employee and rel.get("approval_status") != "APPROVED":
            continue
        src_doc = docs_by_id.get(rel.get("source_document_id"))
        if not src_doc or src_doc.get("access_scope") not in allowed_scopes:
            continue
        tgt_id = rel.get("target_document_id")
        if tgt_id:
            tgt_doc = docs_by_id.get(tgt_id)
            if not tgt_doc or tgt_doc.get("access_scope") not in allowed_scopes:
                continue
        # Strip unauthorized candidate_target_ids as well
        safe_cands = [
            cid
            for cid in (rel.get("candidate_target_ids") or [])
            if cid in docs_by_id and docs_by_id[cid].get("access_scope") in allowed_scopes
        ]
        safe_rel = dict(rel)
        safe_rel["candidate_target_ids"] = safe_cands
        safe_rel["source_title"] = src_doc.get("title")
        safe_rel["source_document_code"] = src_doc.get("document_code")
        if tgt_id and tgt_id in docs_by_id:
            safe_rel["target_title"] = docs_by_id[tgt_id].get("title")
            safe_rel["target_document_code"] = docs_by_id[tgt_id].get("document_code")
        visible.append(safe_rel)
    return visible
