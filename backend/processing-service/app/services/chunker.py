import re
import hashlib


def clean_text(raw: str) -> str:
    if not raw:
        return ""
    # Normalize CRLF, collapse excessive horizontal spaces, keep paragraph breaks
    text = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def compute_content_hash(text: str) -> str:
    normalized = clean_text(text or "")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def split_text_semantic(text: str, max_chars: int = 700, overlap_chars: int = 120) -> list[str]:
    normalized = clean_text(text)
    if not normalized:
        return []
    if len(normalized) <= max_chars:
        return [normalized]

    paragraphs = [p.strip() for p in normalized.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""

    def flush_with_split(long_text: str) -> list[str]:
        sentences = re.split(r"(?<=[.!?])\s+", long_text)
        parts: list[str] = []
        buf = ""
        for sent in sentences:
            if not sent:
                continue
            if len(buf) + len(sent) + 1 <= max_chars:
                buf = f"{buf} {sent}".strip() if buf else sent
            else:
                if buf:
                    parts.append(buf)
                if len(sent) <= max_chars:
                    buf = sent
                else:
                    start = 0
                    step = max(100, max_chars - overlap_chars)
                    while start < len(sent):
                        parts.append(sent[start : start + max_chars].strip())
                        start += step
                    buf = ""
        if buf:
            parts.append(buf)
        return parts

    for para in paragraphs:
        if len(para) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(flush_with_split(para))
            continue

        candidate = f"{current}\n\n{para}" if current else para
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            tail = current[-overlap_chars:].strip() if overlap_chars > 0 and current else ""
            if tail and len(tail) + len(para) + 2 <= max_chars:
                current = f"{tail}\n{para}"
            else:
                current = para

    if current:
        chunks.append(current)

    return chunks


_ROW_LINE_RE = re.compile(r"^\[Dòng\s+(\d+)\]")


def _split_table_rows(
    text: str,
    *,
    max_chars: int = 700,
    fallback_row_start: int | None = None,
) -> list[tuple[str, int | None, int | None]]:
    """Split TABLE_ROW content strictly on row boundaries preserving exact Excel row numbers."""
    lines = [ln.strip() for ln in clean_text(text).splitlines() if ln.strip()]
    if not lines:
        return []

    header_line = ""
    data_lines = lines
    if lines[0].startswith("Cột dữ liệu:"):
        header_line = lines[0]
        data_lines = lines[1:]
        if not data_lines:
            return [(header_line, fallback_row_start, fallback_row_start)]

    chunks: list[tuple[str, int | None, int | None]] = []
    buf: list[str] = []
    buf_rows: list[int] = []
    header_overhead = len(header_line) + 1 if header_line else 0

    def flush() -> None:
        if not buf:
            return
        body = f"{header_line}\n" + "\n".join(buf) if header_line else "\n".join(buf)
        r_start = min(buf_rows) if buf_rows else fallback_row_start
        r_end = max(buf_rows) if buf_rows else fallback_row_start
        chunks.append((body, r_start, r_end))
        buf.clear()
        buf_rows.clear()

    for ln in data_lines:
        cur_len = header_overhead + sum(len(x) + 1 for x in buf)
        if buf and cur_len + len(ln) > max_chars:
            flush()
        buf.append(ln)
        m = _ROW_LINE_RE.match(ln)
        if m:
            buf_rows.append(int(m.group(1)))

    flush()
    return chunks


def build_chunks_from_sections(
    sections: list[dict],
    *,
    max_chars: int = 700,
    overlap_chars: int = 120,
    document_version: int = 1,
) -> list[dict]:
    chunks: list[dict] = []
    chunk_index = 0

    for sec_pos, sec in enumerate(sections, start=1):
        heading = clean_text(sec.get("heading", "")) or "Nội dung tài liệu"
        base_location = clean_text(sec.get("location", "")) or f"Trang 1 · Mục {sec_pos}"
        source_kind = str(sec.get("source_kind") or "EXTRACTED_TEXT")
        section_id = sec.get("id")
        stable_section_id = str(sec.get("stable_section_id") or section_id or f"sec-{sec_pos}")
        page_number = sec.get("page_number")
        sheet_name = sec.get("sheet_name")
        sec_row_start = sec.get("row_start")
        sec_row_end = sec.get("row_end")
        sec_version = int(sec.get("version_number") or document_version)
        parent_ctx = clean_text(sec.get("parent_context", "") or "")
        # Only prepend parent context for explicitly newly tagged sections so legacy hashes stay intact!
        include_parent_ctx = bool(parent_ctx and sec.get("include_parent_context_in_chunk", False))

        if source_kind == "TABLE_ROW":
            row_pieces = _split_table_rows(
                sec.get("content", ""),
                max_chars=max_chars,
                fallback_row_start=sec_row_start,
            )
            for piece_idx, (piece, r_start, r_end) in enumerate(row_pieces):
                enriched_content = f"{heading}\n{piece}" if heading not in piece else piece
                loc = base_location
                if sheet_name and r_start is not None:
                    if r_end is not None and r_end != r_start:
                        loc = f"Trang tính {sheet_name} · Dòng {r_start}–{r_end}"
                    else:
                        loc = f"Trang tính {sheet_name} · Dòng {r_start}"
                chunk_hash = compute_content_hash(enriched_content)
                chunk_id = f"{stable_section_id}:c{piece_idx}:{chunk_hash[:12]}"
                chunks.append(
                    {
                        "chunk_id": chunk_id,
                        "chunk_hash": chunk_hash,
                        "section_id": section_id,
                        "stable_section_id": stable_section_id,
                        "document_version": sec_version,
                        "source_kind": source_kind,
                        "chunk_index": chunk_index,
                        "location": loc,
                        "heading": heading,
                        "content": enriched_content,
                        "page_number": page_number,
                        "sheet_name": sheet_name,
                        "row_start": r_start if r_start is not None else sec_row_start,
                        "row_end": r_end if r_end is not None else sec_row_end,
                    }
                )
                chunk_index += 1
            continue

        body_pieces = split_text_semantic(
            sec.get("content", ""),
            max_chars=max_chars,
            overlap_chars=overlap_chars,
        )
        for piece_idx, piece in enumerate(body_pieces):
            base_enriched = f"{heading}\n{piece}" if heading not in piece else piece
            enriched_content = (
                f"[{parent_ctx}]\n{base_enriched}"
                if include_parent_ctx and parent_ctx not in base_enriched
                else base_enriched
            )
            chunk_hash = compute_content_hash(enriched_content)
            chunk_id = f"{stable_section_id}:c{piece_idx}:{chunk_hash[:12]}"
            chunks.append(
                {
                    "chunk_id": chunk_id,
                    "chunk_hash": chunk_hash,
                    "section_id": section_id,
                    "stable_section_id": stable_section_id,
                    "document_version": sec_version,
                    "source_kind": source_kind,
                    "chunk_index": chunk_index,
                    "location": base_location,
                    "heading": heading,
                    "content": enriched_content,
                    "page_number": page_number,
                    "sheet_name": sheet_name,
                    "row_start": sec_row_start,
                    "row_end": sec_row_end,
                }
            )
            chunk_index += 1

    return chunks
