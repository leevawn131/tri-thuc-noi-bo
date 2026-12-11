import re


def clean_text(raw: str) -> str:
    if not raw:
        return ""
    # Normalize CRLF, collapse excessive horizontal spaces, keep paragraph breaks
    text = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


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


def build_chunks_from_sections(
    sections: list[dict],
    *,
    max_chars: int = 700,
    overlap_chars: int = 120,
) -> list[dict]:
    chunks: list[dict] = []
    chunk_index = 0

    for sec in sections:
        heading = clean_text(sec.get("heading", "")) or "Nội dung tài liệu"
        location = clean_text(sec.get("location", "")) or "Trang 1 · Mục 1"
        body_pieces = split_text_semantic(
            sec.get("content", ""),
            max_chars=max_chars,
            overlap_chars=overlap_chars,
        )
        for piece in body_pieces:
            enriched_content = f"{heading}\n{piece}" if heading not in piece else piece
            chunks.append(
                {
                    "section_id": sec.get("id"),
                    "chunk_index": chunk_index,
                    "location": location,
                    "heading": heading,
                    "content": enriched_content,
                }
            )
            chunk_index += 1

    return chunks
