from collections import deque
from datetime import date
import re
from typing import Any

from app.schemas.document import format_iso_date, parse_iso_date
from app.services.relation_service import (
    EFFECTIVE_IMPACT_TYPES,
    normalize_clause_key,
    normalize_doc_code_key,
    normalize_point_token,
    resolve_legacy_clause_key,
    strip_accents,
)

PRIMARY_SOURCE_KINDS = frozenset({"EXTRACTED_TEXT", "OCR_TEXT", "HUMAN_APPROVED", "TABLE_ROW"})
_CLAUSE_QUERY_RE = re.compile(
    r"(?:điểm\s+([a-zđ])\s+)?(?:khoản\s+(\d+)\s+)?(?:điều\s+(\d+[a-z]?))",
    flags=re.IGNORECASE,
)


def _to_date(val: Any) -> date | None:
    if val is None or val == "":
        return None
    try:
        return parse_iso_date(val)
    except ValueError:
        return None


def is_resolved_impact(rel: dict[str, Any]) -> bool:
    return bool(
        rel.get("approval_status") == "APPROVED"
        and rel.get("resolution_status") == "RESOLVED"
        and rel.get("source_document_id") and rel.get("target_document_id")
        and rel.get("relation_type") in EFFECTIVE_IMPACT_TYPES
        and (rel["relation_type"] != "SUPERSEDES" or rel.get("target_scope") == "DOCUMENT")
    )


def resolve_relation_clause_key(
    rel: dict[str, Any],
    source_section_texts: list[str] | None = None,
) -> tuple[str, bool]:
    return resolve_legacy_clause_key(
        rel.get("target_norm_clause_key"),
        rel.get("target_clause_path"),
        rel.get("evidence_excerpt"),
        *(source_section_texts or []),
    )


def canonicalize_structure_nodes(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Canonicalize legacy 'diem_d' point nodes using original Unicode labels/paths."""
    out: list[dict[str, Any]] = []
    for raw in nodes or []:
        n = dict(raw)
        key = str(n.get("norm_clause_key") or "").strip().lower()
        if key == "diem_d" or key.endswith(".diem_d"):
            canon, ambig = resolve_legacy_clause_key(
                key,
                n.get("raw_heading"),
                n.get("ordinal_label"),
                n.get("display_label"),
                n.get("clause_path"),
            )
            n["norm_clause_key"] = canon
            if ambig:
                n["ambiguous_point"] = True
        out.append(n)

    # Disambiguate a short ASCII heading like "d) Ky ten." when it is the unique
    # unresolved point under its clause/section (e.g. sibling "đ)" resolved to diem_dd).
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for n in out:
        if n.get("ambiguous_point"):
            sid = str(n.get("stable_section_id") or "")
            nk = str(n.get("norm_clause_key") or "")
            groups.setdefault((sid, nk), []).append(n)
    for grp in groups.values():
        if len(grp) == 1:
            n = grp[0]
            head = (n.get("raw_heading") or n.get("ordinal_label") or n.get("display_label") or "").strip()
            if re.match(r"^(?:điểm\s+d[.):]?|\(d\)|d[.)])(?=\s|$)", head, flags=re.IGNORECASE):
                n.pop("ambiguous_point", None)
    return out


def amendment_key(rel: dict[str, Any]) -> str:
    if rel.get("target_scope") not in {"CLAUSE", "PHRASE"}:
        return ""
    if rel.get("relation_type") not in {"AMENDS", "SUPPLEMENTS", "REPEALS", "REPLACES_PHRASE", "CORRIGENDUM"}:
        return ""
    return resolve_relation_clause_key(rel)[0]


def _rel_is_effective_at(rel: dict[str, Any], source_doc: dict[str, Any] | None, as_of: date) -> bool:
    """Only APPROVED relations from non-draft/non-revoked docs whose effective window covers as_of."""
    if not is_resolved_impact(rel):
        return False
    if not source_doc:
        return False
    wf = source_doc.get("workflow_status") or "PUBLISHED"
    if wf in {"DRAFT", "PENDING_REVIEW", "REVOKED"}:
        return False

    eff_from = _to_date(rel.get("effective_from")) or _to_date(source_doc.get("effective_from"))
    eff_to = _to_date(rel.get("effective_to")) or _to_date(source_doc.get("effective_to"))
    if eff_from is not None and eff_from > as_of:
        return False
    if eff_to is not None and eff_to < as_of:
        return False
    return True


def _clause_matches(target_key: str | None, queried_key: str | None) -> bool:
    if not target_key or not queried_key:
        return False
    return target_key == queried_key or queried_key.startswith(f"{target_key}.") or target_key.startswith(f"{queried_key}.")


def resolve_effective_state(
    *,
    root_doc_ids: list[str],
    docs_by_id: dict[str, dict[str, Any]],
    relations: list[dict[str, Any]],
    as_of_date: date,
    allowed_scopes: set[str],
    clause_key: str | None = None,
    max_depth: int = 6,
    max_sources: int = 25,
) -> dict[str, Any]:
    """Resolve effective document/clause status at as_of_date in both directions.

    Guarantees:
    - BASIS/CITES NEVER invalidate or alter target documents or clauses.
    - Unapproved (PROPOSED/REJECTED/NEEDS_RECHECK) relations NEVER alter legal conclusions.
    - Whole-doc SUPERSEDES only applies when effective_from <= as_of_date; future supersedes are reported separately.
    - Clause-level AMENDS/REPEALS/SUPPLEMENTS/REPLACES_PHRASE affect ONLY the targeted clause/point.
    - If an approved active change originates from a restricted document outside allowed_scopes,
      ZERO metadata/ID/code of that restricted doc is leaked; instead affected doc/clause is marked
      withheld_restricted=True so the caller refuses to answer with stale superseded text!
    - Detects real overlapping conflicts on identical (target_doc, clause_key, audience_scope).
    - Bounded BFS prevents infinite cycles (A -> B -> A) and flags chain_truncated if limits hit.
    """
    incoming_by_target: dict[str, list[dict[str, Any]]] = {}
    outgoing_by_source: dict[str, list[dict[str, Any]]] = {}
    for rel in relations:
        if not is_resolved_impact(rel):
            continue
        tgt = rel.get("target_document_id")
        src = rel.get("source_document_id")
        if tgt:
            incoming_by_target.setdefault(tgt, []).append(rel)
        if src:
            outgoing_by_source.setdefault(src, []).append(rel)

    def _single_successor(ids: set[str]) -> bool:
        replaced = {
            r["target_document_id"] for src in ids for r in outgoing_by_source.get(src, [])
            if r["target_document_id"] in ids and r["relation_type"] == "SUPERSEDES"
            and r.get("target_scope") == "DOCUMENT" and _rel_is_effective_at(r, docs_by_id[src], as_of_date)
        }
        return len(ids - replaced) == 1

    visited_docs: set[str] = set()
    queue: deque[tuple[str, int]] = deque((did, 0) for did in root_doc_ids if did in docs_by_id)
    chain_truncated = False

    doc_states: dict[str, dict[str, Any]] = {}
    conflict_groups: list[dict[str, Any]] = []
    seen_conflict_keys: set[str] = set()

    while queue:
        cur_id, depth = queue.popleft()
        if cur_id in visited_docs:
            continue
        if len(visited_docs) >= max_sources or depth > max_depth:
            chain_truncated = True
            continue
        visited_docs.add(cur_id)
        doc = docs_by_id.get(cur_id)
        if not doc:
            continue

        in_rels = incoming_by_target.get(cur_id, [])
        doc_authorized = doc.get("access_scope") in allowed_scopes
        if not doc_authorized:
            continue

        # An amendment is an entry point to a clause, not a successor of the entire
        # amending document. Never propagate the target's status to unrelated sections.
        for rel in outgoing_by_source.get(cur_id, []):
            target = rel["target_document_id"]
            if (amendment_key(rel) and target not in visited_docs
                    and docs_by_id.get(target, {}).get("access_scope") in allowed_scopes):
                queue.append((target, depth + 1))

        active_supersedes: list[dict[str, Any]] = []
        future_supersedes: list[dict[str, Any]] = []
        active_clause_changes: list[dict[str, Any]] = []
        future_clause_changes: list[dict[str, Any]] = []
        withheld_restricted_doc = False
        withheld_restricted_clauses: list[str] = []

        for rel in in_rels:
            r_type = rel.get("relation_type")
            src_id = rel.get("source_document_id")
            src_doc = docs_by_id.get(src_id)
            if not src_doc:
                # A missing endpoint must never make a known change disappear.
                if amendment_key(rel):
                    withheld_restricted_clauses.append(amendment_key(rel))
                else:
                    withheld_restricted_doc = True
                continue
            wf = src_doc.get("workflow_status") or "PUBLISHED"
            if wf in {"DRAFT", "PENDING_REVIEW", "REVOKED"}:
                continue

            src_eff_from = _to_date(rel.get("effective_from")) or _to_date(src_doc.get("effective_from"))
            src_eff_to = _to_date(rel.get("effective_to")) or _to_date(src_doc.get("effective_to"))
            src_allowed = src_doc.get("access_scope") in allowed_scopes

            is_future = src_eff_from is not None and src_eff_from > as_of_date
            is_expired = src_eff_to is not None and src_eff_to < as_of_date
            if is_expired:
                continue

            # Enqueue authorized amending/superseding docs to walk chains (A -> B -> C)
            if src_allowed and src_id not in visited_docs:
                queue.append((src_id, depth + 1))

            if r_type == "SUPERSEDES" and rel.get("target_scope") == "DOCUMENT":
                if is_future:
                    if src_allowed:
                        future_supersedes.append(
                            {
                                "relation_id": rel.get("id"),
                                "by_document_id": src_id,
                                "by_document_code": src_doc.get("document_code"),
                                "by_title": src_doc.get("title"),
                                "effective_from": format_iso_date(src_eff_from),
                                "issued_date": format_iso_date(src_doc.get("issued_date")),
                                "evidence_excerpt": rel.get("evidence_excerpt"),
                            }
                        )
                else:
                    if not src_allowed:
                        # Zero leak: do NOT include src_id, code, title, or excerpt!
                        withheld_restricted_doc = True
                    else:
                        active_supersedes.append(
                            {
                                "relation_id": rel.get("id"),
                                "by_document_id": src_id,
                                "by_document_code": src_doc.get("document_code"),
                                "by_title": src_doc.get("title"),
                                "effective_from": format_iso_date(src_eff_from),
                                "evidence_excerpt": rel.get("evidence_excerpt"),
                            }
                        )
            else:
                tgt_ck, tgt_ambig = resolve_relation_clause_key(rel)
                if is_future:
                    if src_allowed:
                        future_clause_changes.append(
                            {
                                "relation_id": rel.get("id"),
                                "relation_type": r_type,
                                "target_clause_key": tgt_ck or None,
                                "target_clause_path": rel.get("target_clause_path"),
                                "ambiguous_target_point": tgt_ambig,
                                "by_document_id": src_id,
                                "by_document_code": src_doc.get("document_code"),
                                "by_title": src_doc.get("title"),
                                "effective_from": format_iso_date(src_eff_from),
                                "replacement_text": rel.get("replacement_text"),
                                "replaced_phrase": rel.get("replaced_phrase"),
                                "condition_note": rel.get("condition_note"),
                                "audience_scope": rel.get("audience_scope"),
                                "evidence_excerpt": rel.get("evidence_excerpt"),
                            }
                        )
                else:
                    if not src_allowed:
                        if tgt_ambig and tgt_ck.endswith("diem_d"):
                            withheld_restricted_clauses.extend([tgt_ck, f"{tgt_ck}d"])
                        else:
                            withheld_restricted_clauses.append(tgt_ck or "*")
                    else:
                        active_clause_changes.append(
                            {
                                "relation_id": rel.get("id"),
                                "relation_type": r_type,
                                "target_clause_key": tgt_ck or None,
                                "target_clause_path": rel.get("target_clause_path"),
                                "ambiguous_target_point": tgt_ambig,
                                "by_document_id": src_id,
                                "by_document_code": src_doc.get("document_code"),
                                "by_title": src_doc.get("title"),
                                "effective_from": format_iso_date(src_eff_from),
                                "effective_to": format_iso_date(src_eff_to),
                                "replacement_text": rel.get("replacement_text"),
                                "replaced_phrase": rel.get("replaced_phrase"),
                                "condition_note": rel.get("condition_note"),
                                "audience_scope": rel.get("audience_scope"),
                                "evidence_excerpt": rel.get("evidence_excerpt"),
                            }
                        )

        # Conflict check among competing active amendments on exact same (clause_key, audience_scope)
        by_slot: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for ch in active_clause_changes:
            if ch["relation_type"] in {"AMENDS", "REPEALS", "REPLACES_PHRASE", "SUPPLEMENTS"}:
                slot = (ch["target_clause_key"] or "*", strip_accents(ch.get("audience_scope") or "").lower().strip())
                by_slot.setdefault(slot, []).append(ch)
        for (slot_clause, slot_aud), items in by_slot.items():
            if active_supersedes or withheld_restricted_doc:
                continue
            distinct_docs = {it["by_document_id"] for it in items}
            if len(distinct_docs) < 2:
                continue
            if not _single_successor(distinct_docs):
                ck = f"clause_conflict:{cur_id}:{slot_clause}:{slot_aud}"
                if ck not in seen_conflict_keys:
                    seen_conflict_keys.add(ck)
                    conflict_groups.append(
                        {
                            "key": ck,
                            "document_ids": sorted(distinct_docs),
                            "titles": [it["by_title"] for it in items if it.get("by_title")],
                            "clause_key": slot_clause,
                            "reason": "Hai văn bản sửa đổi cùng tác động một điều khoản và chồng lấn thời gian hiệu lực.",
                        }
                    )

        # Also check conflict among competing whole-doc supersedes
        sup_doc_ids = {s["by_document_id"] for s in active_supersedes}
        if len(sup_doc_ids) >= 2:
            if not _single_successor(sup_doc_ids):
                ck = f"supersede_conflict:{cur_id}"
                if ck not in seen_conflict_keys:
                    seen_conflict_keys.add(ck)
                    conflict_groups.append(
                        {
                            "key": ck,
                            "document_ids": sorted(sup_doc_ids),
                            "titles": [s["by_title"] for s in active_supersedes if s.get("by_title")],
                            "clause_key": "*",
                            "reason": "Nhiều văn bản cùng thay thế toàn văn một tài liệu tại cùng thời điểm.",
                        }
                    )

        # Determine effective status summary
        if withheld_restricted_doc:
            eff_status = "WITHHELD_RESTRICTED_SUPERSEDE"
        elif active_supersedes:
            eff_status = "SUPERSEDED_AS_OF"
        else:
            eff_status = "ACTIVE_WITH_AMENDMENTS" if active_clause_changes else "ACTIVE"

        # If caller queried a specific clause_key, check restricted override for that clause too
        clause_withheld = bool(
            withheld_restricted_doc
            or (
                clause_key
                and any(_clause_matches(wk, clause_key) or wk == "*" for wk in withheld_restricted_clauses)
            )
        )

        # Sort chronological oldest -> newest
        active_clause_changes.sort(key=lambda x: x.get("effective_from") or "")
        future_clause_changes.sort(key=lambda x: x.get("effective_from") or "")

        doc_states[cur_id] = {
            "document_id": cur_id,
            "document_code": doc.get("document_code"),
            "title": doc.get("title"),
            "effective_status": eff_status,
            "withheld_restricted": withheld_restricted_doc,
            "clause_withheld_restricted": clause_withheld,
            "withheld_clause_keys": sorted(set(withheld_restricted_clauses)),
            "chain_truncated": False,
            "superseded_by": active_supersedes,
            "future_supersedes": future_supersedes,
            "active_clause_changes": active_clause_changes,
            "future_clause_changes": future_clause_changes,
        }

    # Transitive propagation: if B amends A (clause X) and C (restricted) amends/supersedes B,
    # A's clause X MUST ALSO be marked withheld_restricted so stale A/B text never leaks!
    changed = True
    while changed:
        changed = False
        for doc_id, st in doc_states.items():
            for sup in st.get("superseded_by") or []:
                b_st = doc_states.get(sup.get("by_document_id"))
                if b_st and (b_st.get("withheld_restricted") or b_st.get("withheld_clause_keys")):
                    if not sup.get("withheld_restricted"):
                        sup["withheld_restricted"] = True
                        changed = True
                    if not st.get("withheld_restricted"):
                        st["withheld_restricted"] = True
                        st["clause_withheld_restricted"] = True
                        st["effective_status"] = "WITHHELD_RESTRICTED_SUPERSEDE"
                        changed = True
            for ch in st.get("active_clause_changes") or []:
                b_st = doc_states.get(ch.get("by_document_id"))
                if b_st and (b_st.get("withheld_restricted") or b_st.get("withheld_clause_keys")):
                    if not ch.get("withheld_restricted"):
                        ch["withheld_restricted"] = True
                        wk = ch.get("target_clause_key") or "*"
                        if wk not in st["withheld_clause_keys"]:
                            st["withheld_clause_keys"].append(wk)
                            st["withheld_clause_keys"].sort()
                        if (
                            wk == "*"
                            or not clause_key
                            or _clause_matches(wk, clause_key)
                        ):
                            st["clause_withheld_restricted"] = True
                        changed = True

    # Keep the old amendments for timeline queries only.
    for state in doc_states.values():
        if state["superseded_by"] or state["withheld_restricted"]:
            state["historical_clause_changes"] = state["active_clause_changes"]
            state["active_clause_changes"] = []

    if chain_truncated:
        for did in root_doc_ids:
            if did in doc_states:
                doc_states[did]["chain_truncated"] = True

    return {
        "as_of_date": as_of_date.isoformat(),
        "chain_truncated": chain_truncated,
        "doc_states": doc_states,
        "conflict_groups": conflict_groups,
    }


def section_clause_keys(
    section: dict[str, Any],
    *,
    structure_nodes_by_section: dict[str, list[dict[str, Any]]] | None = None,
) -> list[str]:
    """Return normalized clause keys attached to a section via structure nodes and heading."""
    keys: list[str] = []
    sec_id = section.get("stable_section_id") or section.get("id")
    if structure_nodes_by_section and sec_id:
        for n in structure_nodes_by_section.get(str(sec_id)) or []:
            nk = (n.get("norm_clause_key") or "").strip().lower()
            if nk and nk not in keys:
                keys.append(nk)
    h_key = normalize_clause_key(section.get("heading") or "")
    if h_key and h_key not in keys:
        keys.append(h_key)
    dh_key = normalize_clause_key(section.get("display_heading") or "")
    if dh_key and dh_key not in keys:
        keys.append(dh_key)
    return keys


def classify_section_against_changes(
    section: dict[str, Any],
    active_clause_changes: list[dict[str, Any]],
    *,
    structure_nodes_by_section: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Classify a base section against active clause changes.

    Returns:
      - ('UNAFFECTED', [])
      - ('REPLACED', matching_changes): exact/ancestor change replaces whole section
      - ('PARTIAL', matching_changes): change hits a sub-clause inside section (e.g. dieu_4.khoan_2 inside dieu_4)
    """
    if not active_clause_changes:
        return "UNAFFECTED", []
    sec_keys = section_clause_keys(section, structure_nodes_by_section=structure_nodes_by_section)
    replaced_hits: list[dict[str, Any]] = []
    partial_hits: list[dict[str, Any]] = []

    for ch in active_clause_changes:
        tgt_ck = (ch.get("target_clause_key") or "").strip().lower()
        if not tgt_ck or tgt_ck == "*":
            replaced_hits.append(ch)
            continue
        # One section can carry both the article and all its child nodes.
        # An exact child hit must not discard the rest of that article just
        # because the repository returned the child before its parent.
        if any(tgt_ck.startswith(f"{sk}.") for sk in sec_keys):
            partial_hits.append(ch)
        elif any(sk == tgt_ck or sk.startswith(f"{tgt_ck}.") for sk in sec_keys):
            replaced_hits.append(ch)
        # Also catch section where heading lacks normalized key but matches article number in content
        if not sec_keys:
            content_ck = normalize_clause_key((section.get("content") or "")[:120])
            if content_ck == tgt_ck:
                replaced_hits.append(ch)

    if replaced_hits:
        return "REPLACED", replaced_hits + partial_hits
    if partial_hits:
        return "PARTIAL", partial_hits
    return "UNAFFECTED", []


def select_relevant_primary_sections(
    question: str,
    sections: list[dict[str, Any]],
    *,
    limit: int = 4,
    structure_nodes: list[dict[str, Any]] | None = None,
    clause_keys: list[str] | None = None,
    preferred_section_ids: set[str] | None = None,
    require_positive_match: bool = False,
) -> list[dict[str, Any]]:
    """Question- and structure-aware scoring across ALL primary sections.

    Uses document_structure_nodes (when available) so deep clauses/sub-clauses and parent
    headings are resolved accurately without guessing via secs[:2].
    """
    primary = [s for s in sections if (s.get("source_kind") or "EXTRACTED_TEXT") in PRIMARY_SOURCE_KINDS]
    if not primary:
        return []
    if not (question or "").strip() and not clause_keys and not preferred_section_ids:
        return [] if require_positive_match else primary[:limit]

    nodes_by_sec: dict[str, list[dict[str, Any]]] = {}
    for n in canonicalize_structure_nodes(structure_nodes or []):
        sid = n.get("stable_section_id")
        if sid:
            nodes_by_sec.setdefault(str(sid), []).append(n)

    q_ascii = strip_accents(question or "").lower()
    _stopwords = {
        "la", "gi", "cua", "cho", "va", "co", "duoc", "trong", "nhu", "the", "nao",
        "bao", "nhieu", "ngay", "thang", "nam", "may", "khi", "tu", "den", "voi",
        "theo", "cac", "nhung", "mot", "tai", "nay", "hien", "toi", "can", "xem",
        "quy", "dinh", "van", "ban", "da", "chua", "khong", "se", "dang", "tren",
    }
    q_tokens = {
        w for w in re.split(r"[^a-z0-9]+", q_ascii)
        if len(w) >= 2 and w not in _stopwords and not w.isdigit()
    }
    q_clause_keys = set(ck.strip().lower() for ck in (clause_keys or []) if ck)
    for m in _CLAUSE_QUERY_RE.finditer(question or ""):
        parts = []
        if m.group(3):
            parts.append(f"dieu_{m.group(3).lower()}")
        if m.group(2):
            parts.append(f"khoan_{m.group(2)}")
        if m.group(1):
            parts.append(f"diem_{normalize_point_token(m.group(1))}")
        if parts:
            q_clause_keys.add(".".join(parts))

    scored: list[tuple[float, int, dict[str, Any]]] = []
    for idx, sec in enumerate(primary):
        sid = str(sec.get("stable_section_id") or sec.get("id") or "")
        heading = strip_accents(f"{sec.get('heading') or ''} {sec.get('display_heading') or ''}").lower()
        body = strip_accents(sec.get("content") or "").lower()
        sec_nodes = nodes_by_sec.get(sid) or []
        node_keys = {(n.get("norm_clause_key") or "").lower() for n in sec_nodes if n.get("norm_clause_key")}
        h_key = normalize_clause_key(sec.get("heading") or "")
        if h_key:
            node_keys.add(h_key)

        score = 0.0
        if preferred_section_ids and sid in preferred_section_ids:
            score += 25.0
        for qk in q_clause_keys:
            if any(_clause_matches(nk, qk) for nk in node_keys):
                score += 22.0
            elif qk.replace("_", " ") in body:
                score += 10.0
        for tok in q_tokens:
            if tok in heading:
                score += 3.0
            elif tok in body:
                score += 1.5
        if score > 0 and ("ngoai le" in body or "tru truong hop" in body or "phu luc" in heading):
            score += 0.5
        scored.append((score, idx, sec))

    scored.sort(key=lambda item: (-item[0], item[1]))
    if require_positive_match and (not scored or scored[0][0] <= 0):
        return []
    chosen_indices: list[int] = []
    for sc, idx, _ in scored:
        if sc <= 0 and chosen_indices:
            break
        if require_positive_match and sc <= 0:
            continue
        chosen_indices.append(idx)
        # Keep adjacent exception / appendix continuation chunk right after a top hit
        if sc > 0 and idx + 1 < len(primary) and len(chosen_indices) < limit:
            nxt_text = strip_accents(
                f"{primary[idx + 1].get('heading', '')} {primary[idx + 1].get('content', '')}"
            ).lower()
            if any(kw in nxt_text for kw in ("ngoai le", "tru truong hop", "luu y", "tiep theo", "phu luc")):
                if (idx + 1) not in chosen_indices:
                    chosen_indices.append(idx + 1)
        if len(chosen_indices) >= limit:
            break

    return [primary[i] for i in chosen_indices]


def topic_conflict_key(doc: dict[str, Any]) -> str | None:
    """Include issuing_body alongside normalized code so different agencies sharing a short code do not false-conflict."""
    norm_code = normalize_doc_code_key(doc.get("document_code"))
    if not norm_code:
        return None
    norm_body = strip_accents(doc.get("issuing_body") or "").upper().strip()
    return f"code:{norm_code}|body:{norm_body}" if norm_body else f"code:{norm_code}"
