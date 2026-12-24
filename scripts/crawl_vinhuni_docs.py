#!/usr/bin/env python3
"""Trình thu thập công khai văn bản và tệp đính kèm từ https://vinhuni.edu.vn.

Tôn trọng robots.txt (Allow: /), giới hạn đồng thời nhẹ nhàng, khử trùng lặp URL,
kiểm tra an toàn HTML-404/CAPTCHA và lưu bảng tổng hợp manifest CSV/JSON.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
from dataclasses import asdict, dataclass
import hashlib
import html
import json
from pathlib import Path
import re
import shutil
import time
from urllib.parse import quote, unquote, urljoin, urlparse

import httpx

BASE_URL = "https://vinhuni.edu.vn"
DEFAULT_OUTPUT_DIR = Path("data/vinhuni-docs")
MIN_FREE_DISK_BYTES = 5 * 1024 * 1024 * 1024  # 5 GB
REQUEST_DELAY_SECONDS = 0.15
MAX_RETRIES = 3

DOCUMENT_EXTENSIONS: tuple[str, ...] = (
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".txt",
    ".rtf",
    ".odt",
    ".ods",
    ".zip",
    ".rar",
    ".7z",
)
EXT_PATTERN = "|".join(ext.lstrip(".") for ext in DOCUMENT_EXTENSIONS)
FILE_LINK_RE = re.compile(
    rf"""(?:href|src)\s*=\s*["']([^"']+\.(?:{EXT_PATTERN})(?:\?[^"']*)?)["']""",
    re.IGNORECASE,
)
DRIVE_LINK_RE = re.compile(
    r"""(?:href|src)\s*=\s*["'](https?://drive\.google\.com/file/d/([A-Za-z0-9_-]+)[^"']*)["']""",
    re.IGNORECASE,
)
DRIVE_OPEN_RE = re.compile(
    r"""(?:href|src)\s*=\s*["'](https?://drive\.google\.com/open\?id=([A-Za-z0-9_-]+)[^"']*)["']""",
    re.IGNORECASE,
)

# Danh sách (folder_name, category_code, slug, entry_path)
CATEGORY_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("01_quy-che-quy-dinh", "c08.03", "cac-quy-che-quy-dinh", "cac-quy-che-quy-dinh-c08.03l0vp0a0.html"),
    ("02_quy-trinh-iso", "c216", "quy-trinh-quan-ly-chat-luong-iso", "quy-trinh-quan-ly-chat-luong-iso-c216l0vp0a0.html"),
    ("03_cong-khai", "c08.01", "quy-dinh-cong-khai", "quy-dinh-cong-khai-c08.01l0vp0a0.html"),
    ("03_cong-khai", "c08.02", "bao-cao-cong-khai-hang-nam", "bao-cao-cong-khai-hang-nam-c08.02l0vp0a0.html"),
    ("03_cong-khai", "c08.05", "cac-thong-tin-cong-khai-khac", "cac-thong-tin-cong-khai-khac-c08.05l0vp0a0.html"),
    ("04_dam-bao-chat-luong", "c07.01", "ke-hoach-va-ket-qua-hoat-dong-dbcl", "ke-hoach-va-ket-qua-hoat-dong-dbcl-c07.01l0vp0a0.html"),
    ("04_dam-bao-chat-luong", "c07.05", "quy-trinh-khao-sat-cac-ben-lien-quan", "quy-trinh-khao-sat-cac-ben-lien-quan-c07.05l0vp0a0.html"),
    ("04_dam-bao-chat-luong", "c07.06", "cac-van-ban-lien-quan-den-dbcl", "cac-van-ban-lien-quan-den-dbcl-c07.06l0vp0a0.html"),
    ("05_van-ban-bieu-mau-khcn", "c03.08", "van-ban-bieu-mau", "van-ban-bieu-mau-c03.08l0vp0a0.html"),
    ("06_thong-bao", "c19", "thong-bao", "thong-bao-c19l0vp0a0.html"),
)

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 "
        "KnowDeskAcademicCrawler/1.0"
    ),
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}


class AntiBotChallengeError(RuntimeError):
    """Ngoại lệ khi phát hiện CAPTCHA / Cloudflare challenge."""


class DiskSpaceLowError(RuntimeError):
    """Ngoại lệ khi dung lượng trống xuống dưới ngưỡng an toàn."""


@dataclass
class ArticleTask:
    folder: str
    category_code: str
    article_url: str


@dataclass
class ManifestRow:
    folder: str
    category_code: str
    article_title: str
    article_url: str
    file_url: str
    filename: str
    extension: str
    size_bytes: int
    status: str
    local_path: str
    error: str


def normalize_url(raw_url: str, page_url: str = BASE_URL) -> str:
    """Chuẩn hóa URL tương đối/tuyệt đối và percent-encode khoảng trắng, dấu tiếng Việt."""
    joined = urljoin(page_url, html.unescape(raw_url.strip()))
    parsed = urlparse(joined)
    decoded_path = unquote(parsed.path)
    encoded_path = quote(decoded_path, safe="/:@!$&'()*+,;=-._~")
    rebuilt = parsed._replace(path=encoded_path, fragment="")
    return rebuilt.geturl()


def _detect_antibot(status_code: int, text_sample: str, url: str) -> None:
    if status_code not in (403, 429, 503):
        return
    lower = (text_sample or "")[:4000].lower()
    markers = ("cf-turnstile", "verify you are human", "just a moment", "challenge-platform", "hcaptcha", "g-recaptcha")
    if any(m in lower for m in markers):
        raise AntiBotChallengeError(
            f"Phát hiện cổng xác minh chống bot/CAPTCHA (HTTP {status_code}) tại {url}. Dừng cào."
        )


def _check_disk_space(target_dir: Path) -> None:
    check_path = target_dir if target_dir.exists() else target_dir.parent
    while not check_path.exists() and check_path != check_path.parent:
        check_path = check_path.parent
    free_bytes = shutil.disk_usage(check_path).free
    if free_bytes < MIN_FREE_DISK_BYTES:
        free_gb = free_bytes / (1024**3)
        raise DiskSpaceLowError(
            f"Dung lượng ổ đĩa trống chỉ còn {free_gb:.2f} GB (< 5 GB). Dừng tải để đảm bảo an toàn."
        )


async def fetch_text_with_retry(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    url: str,
) -> str:
    """Tải nội dung HTML với semaphore, delay nhẹ và retry cho lỗi tạm thời."""
    last_exc: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        async with sem:
            await asyncio.sleep(REQUEST_DELAY_SECONDS)
            try:
                resp = await client.get(url, timeout=30.0)
                _detect_antibot(resp.status_code, resp.text, url)
                if resp.status_code == 404:
                    return ""
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise httpx.HTTPStatusError(
                        f"HTTP {resp.status_code}", request=resp.request, response=resp
                    )
                resp.raise_for_status()
                return resp.text
            except AntiBotChallengeError:
                raise
            except httpx.TooManyRedirects:
                return ""
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError, httpx.HTTPError) as exc:
                last_exc = exc
        if attempt < MAX_RETRIES:
            await asyncio.sleep(1.0 * attempt)
    if last_exc:
        raise last_exc
    return ""


def parse_last_page(html_text: str, category_code: str) -> int:
    esc = re.escape(category_code)
    matches = re.findall(rf"cuoi-{esc}l0vp(\d+)a0\.html", html_text, flags=re.IGNORECASE)
    if matches:
        return max(int(m) for m in matches)
    all_pages = re.findall(rf"-{esc}l0vp(\d+)a0\.html", html_text, flags=re.IGNORECASE)
    if all_pages:
        return max(int(m) for m in all_pages)
    return 0


def extract_category_articles(html_text: str, category_code: str, list_url: str) -> list[str]:
    esc = re.escape(category_code)
    pattern = re.compile(rf"""href\s*=\s*["']([^"']*-{esc}l0v\d+p\d+a[1-9]\d*\.html)["']""", re.IGNORECASE)
    urls: list[str] = []
    seen: set[str] = set()
    for match in pattern.findall(html_text):
        full = normalize_url(match, list_url)
        if full not in seen:
            seen.add(full)
            urls.append(full)
    return urls


def extract_article_title(html_text: str, fallback_url: str) -> str:
    for pat in (
        r"<h1[^>]*>(.*?)</h1>",
        r"<div[^>]+class=[\"'][^\"']*title[^\"']*[\"'][^>]*>(.*?)</div>",
        r"<title[^>]*>(.*?)</title>",
    ):
        m = re.search(pat, html_text, flags=re.IGNORECASE | re.DOTALL)
        if m:
            cleaned = re.sub(r"<[^>]+>", " ", m.group(1))
            cleaned = html.unescape(re.sub(r"\s+", " ", cleaned)).strip()
            cleaned = re.sub(r"^VinhUni\s*-\s*Trường Đại học Vinh\s*", "", cleaned, flags=re.IGNORECASE).strip()
            if cleaned and len(cleaned) >= 4:
                return cleaned[:300]
    return Path(urlparse(fallback_url).path).stem


def extract_attachments(html_text: str, article_url: str) -> list[tuple[str, str, bool]]:
    """Trả về danh sách (file_url, suggested_ext, is_external_drive)."""
    results: list[tuple[str, str, bool]] = []
    seen: set[str] = set()

    for raw_link in FILE_LINK_RE.findall(html_text):
        norm = normalize_url(raw_link, article_url)
        ext = Path(urlparse(norm).path).suffix.lower()
        if ext in DOCUMENT_EXTENSIONS and norm not in seen:
            seen.add(norm)
            results.append((norm, ext, False))

    for _, file_id in DRIVE_LINK_RE.findall(html_text) + DRIVE_OPEN_RE.findall(html_text):
        dl_url = f"https://drive.google.com/uc?export=download&id={file_id}"
        if dl_url not in seen:
            seen.add(dl_url)
            results.append((dl_url, "", True))

    return results


def sanitize_filename(raw_name: str, fallback_url: str, forced_ext: str = "") -> tuple[str, str]:
    decoded = unquote(raw_name or "").strip()
    if not decoded:
        decoded = unquote(Path(urlparse(fallback_url).path).name) or "document"
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", decoded)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    path_obj = Path(cleaned)
    ext = (path_obj.suffix or forced_ext).lower()
    stem = path_obj.stem if path_obj.suffix else cleaned
    if not stem:
        stem = "document"
    max_stem_len = max(20, 160 - len(ext))
    if len(stem) > max_stem_len:
        stem = stem[:max_stem_len].rstrip(" ._")
    final_name = f"{stem}{ext}" if ext else stem
    return final_name, ext


def filename_from_content_disposition(header_val: str | None) -> str:
    if not header_val:
        return ""
    m_star = re.search(r"filename\*\s*=\s*(?:UTF-8''|utf-8'')([^;]+)", header_val)
    if m_star:
        return unquote(m_star.group(1).strip().strip('"'))
    m_plain = re.search(r'filename\s*=\s*"([^"]+)"|filename\s*=\s*([^;\s]+)', header_val)
    if m_plain:
        return (m_plain.group(1) or m_plain.group(2) or "").strip()
    return ""


def _looks_like_html_payload(content_type: str, head_bytes: bytes) -> bool:
    ctype = (content_type or "").lower()
    if "text/html" in ctype or "application/xhtml+xml" in ctype:
        return True
    head_txt = head_bytes[:512].lstrip().lower()
    return head_txt.startswith((b"<!doctype html", b"<html", b"<!doctype", b"<head"))


def resolve_unique_dest(folder_dir: Path, filename: str, file_url: str, claimed_paths: set[Path]) -> Path:
    candidate = folder_dir / filename
    if candidate not in claimed_paths:
        claimed_paths.add(candidate)
        return candidate
    short_hash = hashlib.sha1(file_url.encode("utf-8")).hexdigest()[:6]
    p = Path(filename)
    unique_name = f"{p.stem}_{short_hash}{p.suffix}"
    candidate = folder_dir / unique_name
    claimed_paths.add(candidate)
    return candidate


async def download_attachment(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    output_root: Path,
    folder: str,
    category_code: str,
    article_title: str,
    article_url: str,
    file_url: str,
    suggested_ext: str,
    is_drive: bool,
    claimed_paths: set[Path],
    previous_manifest: dict[str, str],
) -> ManifestRow:
    """Tải một tệp đính kèm với kiểm tra HTML-404, dung lượng đĩa và resume."""
    folder_dir = output_root / folder
    folder_dir.mkdir(parents=True, exist_ok=True)

    # Kiểm tra resume từ manifest cũ trước nếu có
    prev_rel = previous_manifest.get(file_url)
    if prev_rel:
        prev_path = output_root / prev_rel
        if prev_path.exists() and prev_path.stat().st_size > 0:
            claimed_paths.add(prev_path)
            return ManifestRow(
                folder=folder,
                category_code=category_code,
                article_title=article_title,
                article_url=article_url,
                file_url=file_url,
                filename=prev_path.name,
                extension=prev_path.suffix.lower(),
                size_bytes=prev_path.stat().st_size,
                status="skipped_existing",
                local_path=str(prev_path.relative_to(output_root)),
                error="",
            )

    raw_name = Path(urlparse(file_url).path).name if not is_drive else ""
    safe_name, ext = sanitize_filename(raw_name, file_url, suggested_ext)
    if not is_drive:
        tentative = folder_dir / safe_name
        if tentative.exists() and tentative.stat().st_size > 0 and tentative not in claimed_paths:
            claimed_paths.add(tentative)
            return ManifestRow(
                folder=folder,
                category_code=category_code,
                article_title=article_title,
                article_url=article_url,
                file_url=file_url,
                filename=tentative.name,
                extension=tentative.suffix.lower(),
                size_bytes=tentative.stat().st_size,
                status="skipped_existing",
                local_path=str(tentative.relative_to(output_root)),
                error="",
            )

    last_err = ""
    for attempt in range(1, MAX_RETRIES + 1):
        _check_disk_space(output_root)
        async with sem:
            await asyncio.sleep(REQUEST_DELAY_SECONDS)
            try:
                async with client.stream("GET", file_url, timeout=45.0) as resp:
                    if resp.status_code == 404:
                        return ManifestRow(
                            folder=folder,
                            category_code=category_code,
                            article_title=article_title,
                            article_url=article_url,
                            file_url=file_url,
                            filename=safe_name,
                            extension=ext,
                            size_bytes=0,
                            status="not_found_404",
                            local_path="",
                            error="HTTP 404",
                        )
                    if resp.status_code in (403, 429, 500, 502, 503, 504):
                        sample = (await resp.aread())[:2048].decode("utf-8", errors="ignore")
                        _detect_antibot(resp.status_code, sample, file_url)
                        if resp.status_code == 403 and not is_drive:
                            return ManifestRow(
                                folder=folder,
                                category_code=category_code,
                                article_title=article_title,
                                article_url=article_url,
                                file_url=file_url,
                                filename=safe_name,
                                extension=ext,
                                size_bytes=0,
                                status="forbidden_403",
                                local_path="",
                                error="HTTP 403",
                            )
                        raise httpx.HTTPStatusError(
                            f"HTTP {resp.status_code}", request=resp.request, response=resp
                        )
                    resp.raise_for_status()

                    ctype = resp.headers.get("content-type", "")
                    cd_name = filename_from_content_disposition(resp.headers.get("content-disposition"))
                    if cd_name:
                        safe_name, ext = sanitize_filename(cd_name, file_url, suggested_ext)

                    chunk_iter = resp.aiter_bytes(chunk_size=65536)
                    first_chunk = b""
                    try:
                        first_chunk = await chunk_iter.__anext__()
                    except StopAsyncIteration:
                        first_chunk = b""

                    if _looks_like_html_payload(ctype, first_chunk):
                        return ManifestRow(
                            folder=folder,
                            category_code=category_code,
                            article_title=article_title,
                            article_url=article_url,
                            file_url=file_url,
                            filename=safe_name,
                            extension=ext,
                            size_bytes=0,
                            status="external_drive_link" if is_drive else "html_error_page",
                            local_path="",
                            error="Phản hồi là trang HTML thay vì tệp nhị phân",
                        )

                    if not first_chunk:
                        return ManifestRow(
                            folder=folder,
                            category_code=category_code,
                            article_title=article_title,
                            article_url=article_url,
                            file_url=file_url,
                            filename=safe_name,
                            extension=ext,
                            size_bytes=0,
                            status="empty_file",
                            local_path="",
                            error="Tệp tải về rỗng (0 bytes)",
                        )

                    dest = resolve_unique_dest(folder_dir, safe_name, file_url, claimed_paths)
                    part_path = dest.with_suffix(dest.suffix + ".part")
                    total_bytes = 0
                    try:
                        with part_path.open("wb") as out_f:
                            out_f.write(first_chunk)
                            total_bytes += len(first_chunk)
                            async for chunk in chunk_iter:
                                out_f.write(chunk)
                                total_bytes += len(chunk)
                        part_path.replace(dest)
                    except Exception:
                        if part_path.exists():
                            part_path.unlink(missing_ok=True)
                        raise

                    return ManifestRow(
                        folder=folder,
                        category_code=category_code,
                        article_title=article_title,
                        article_url=article_url,
                        file_url=file_url,
                        filename=dest.name,
                        extension=dest.suffix.lower(),
                        size_bytes=total_bytes,
                        status="downloaded",
                        local_path=str(dest.relative_to(output_root)),
                        error="",
                    )
            except (AntiBotChallengeError, DiskSpaceLowError):
                raise
            except httpx.TooManyRedirects as exc:
                return ManifestRow(
                    folder=folder,
                    category_code=category_code,
                    article_title=article_title,
                    article_url=article_url,
                    file_url=file_url,
                    filename=safe_name,
                    extension=ext,
                    size_bytes=0,
                    status="redirect_error",
                    local_path="",
                    error=str(exc)[:240],
                )
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError, httpx.HTTPError) as exc:
                last_err = str(exc)
        if attempt < MAX_RETRIES:
            await asyncio.sleep(1.0 * attempt)

    return ManifestRow(
        folder=folder,
        category_code=category_code,
        article_title=article_title,
        article_url=article_url,
        file_url=file_url,
        filename=safe_name,
        extension=ext,
        size_bytes=0,
        status="error",
        local_path="",
        error=last_err[:240],
    )


def load_previous_manifest(output_root: Path) -> dict[str, str]:
    manifest_json = output_root / "manifest.json"
    if not manifest_json.exists():
        return {}
    try:
        rows = json.loads(manifest_json.read_text(encoding="utf-8"))
        mapping: dict[str, str] = {}
        for row in rows:
            if row.get("status") in {"downloaded", "skipped_existing"} and row.get("file_url") and row.get("local_path"):
                mapping[row["file_url"]] = row["local_path"]
        return mapping
    except Exception:
        return {}


def write_manifests(output_root: Path, rows: list[ManifestRow]) -> None:
    output_root.mkdir(parents=True, exist_ok=True)
    csv_path = output_root / "manifest.csv"
    json_path = output_root / "manifest.json"

    fieldnames = [
        "folder",
        "category_code",
        "article_title",
        "article_url",
        "file_url",
        "filename",
        "extension",
        "size_bytes",
        "status",
        "local_path",
        "error",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(asdict(r))

    json_path.write_text(
        json.dumps([asdict(r) for r in rows], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


async def crawl_all(
    output_root: Path,
    concurrency: int,
    max_pages: int | None,
    category_filter: set[str] | None,
) -> int:
    start_ts = time.monotonic()
    output_root.mkdir(parents=True, exist_ok=True)
    _check_disk_space(output_root)

    previous_manifest = load_previous_manifest(output_root)
    sem = asyncio.Semaphore(max(1, concurrency))
    specs = [s for s in CATEGORY_SPECS if not category_filter or s[1] in category_filter]
    if not specs:
        raise ValueError("Không khớp mã chuyên mục hợp lệ nào.")

    seen_article_urls: set[str] = set()
    articles: list[ArticleTask] = []
    total_list_pages_scanned = 0

    async with httpx.AsyncClient(
        follow_redirects=True,
        headers=BROWSER_HEADERS,
        limits=httpx.Limits(max_connections=max(8, concurrency * 2), max_keepalive_connections=concurrency),
    ) as client:
        # Giai đoạn 1: Duyệt các chuyên mục & phân trang để gom bài viết
        for folder, code, slug, entry_path in specs:
            entry_url = f"{BASE_URL}/{entry_path}"
            first_html = await fetch_text_with_retry(client, sem, entry_url)
            if not first_html:
                print(f"[WARN] Không đọc được trang đầu chuyên mục {code}: {entry_url}", flush=True)
                continue

            detected_last = parse_last_page(first_html, code)
            target_last = min(detected_last, max_pages) if max_pages is not None else detected_last
            total_list_pages_scanned += 1
            cat_count_before = len(articles)

            for art_url in extract_category_articles(first_html, code, entry_url):
                if art_url not in seen_article_urls:
                    seen_article_urls.add(art_url)
                    articles.append(ArticleTask(folder=folder, category_code=code, article_url=art_url))

            async def scan_page(page_num: int) -> list[str]:
                page_url = f"{BASE_URL}/{slug}-{code}l0vp{page_num}a0.html"
                page_html = await fetch_text_with_retry(client, sem, page_url)
                return extract_category_articles(page_html, code, page_url) if page_html else []

            if target_last >= 2:
                page_nums = list(range(2, target_last + 1))
                page_results = await asyncio.gather(*(scan_page(p) for p in page_nums))
                total_list_pages_scanned += len(page_nums)
                for art_urls in page_results:
                    for art_url in art_urls:
                        if art_url not in seen_article_urls:
                            seen_article_urls.add(art_url)
                            articles.append(
                                ArticleTask(folder=folder, category_code=code, article_url=art_url)
                            )

            cat_added = len(articles) - cat_count_before
            print(
                f"[SCAN] {folder}/{code}: detected_pages={max(1, detected_last)}, "
                f"scanned_pages={max(1, target_last)}, unique_articles={cat_added}",
                flush=True,
            )

        print(
            f"[SCAN DONE] Tổng số trang danh sách: {total_list_pages_scanned} | "
            f"Tổng bài viết duy nhất: {len(articles)}",
            flush=True,
        )

        # Giai đoạn 2: Đọc từng bài viết để lấy link tệp đính kèm
        seen_file_urls: set[str] = set()
        pending_files: list[tuple[str, str, str, str, str, str, bool]] = []

        async def inspect_article(task: ArticleTask) -> tuple[ArticleTask, str, list[tuple[str, str, bool]]]:
            art_html = await fetch_text_with_retry(client, sem, task.article_url)
            if not art_html:
                return task, Path(task.article_url).stem, []
            title = extract_article_title(art_html, task.article_url)
            attachments = extract_attachments(art_html, task.article_url)
            return task, title, attachments

        batch_size = 24
        for idx in range(0, len(articles), batch_size):
            batch = articles[idx : idx + batch_size]
            inspected = await asyncio.gather(*(inspect_article(t) for t in batch))
            for task, title, attachments in inspected:
                for f_url, ext, is_drive in attachments:
                    if f_url not in seen_file_urls:
                        seen_file_urls.add(f_url)
                        pending_files.append(
                            (task.folder, task.category_code, title, task.article_url, f_url, ext, is_drive)
                        )
            done = min(idx + batch_size, len(articles))
            print(
                f"[ARTICLES] {done}/{len(articles)} bài đã quét -> {len(pending_files)} tệp đính kèm duy nhất",
                flush=True,
            )

        # Giai đoạn 3: Tải toàn bộ tệp đính kèm duy nhất
        claimed_paths: set[Path] = set()
        manifest_rows: list[ManifestRow] = []

        dl_batch = 16
        for idx in range(0, len(pending_files), dl_batch):
            chunk = pending_files[idx : idx + dl_batch]
            rows = await asyncio.gather(
                *(
                    download_attachment(
                        client,
                        sem,
                        output_root,
                        folder,
                        code,
                        title,
                        art_url,
                        f_url,
                        ext,
                        is_drive,
                        claimed_paths,
                        previous_manifest,
                    )
                    for folder, code, title, art_url, f_url, ext, is_drive in chunk
                )
            )
            manifest_rows.extend(rows)
            write_manifests(output_root, manifest_rows)
            done = min(idx + dl_batch, len(pending_files))
            ok_so_far = sum(1 for r in manifest_rows if r.status in {"downloaded", "skipped_existing"})
            print(
                f"[DOWNLOAD] {done}/{len(pending_files)} tệp đã xử lý (thành công: {ok_so_far})",
                flush=True,
            )

    write_manifests(output_root, manifest_rows)
    elapsed = time.monotonic() - start_ts

    by_status: dict[str, int] = {}
    by_ext: dict[str, int] = {}
    by_folder: dict[str, int] = {}
    total_bytes = 0
    for r in manifest_rows:
        by_status[r.status] = by_status.get(r.status, 0) + 1
        if r.status in {"downloaded", "skipped_existing"}:
            total_bytes += r.size_bytes
            by_ext[r.extension or "(no_ext)"] = by_ext.get(r.extension or "(no_ext)", 0) + 1
            by_folder[r.folder] = by_folder.get(r.folder, 0) + 1

    print("\n=== TỔNG KẾT THU THẬP VINHUNI.EDU.VN ===", flush=True)
    print(f"Thời gian: {elapsed:.1f}s | Thư mục lưu: {output_root.resolve()}", flush=True)
    print(f"Trang danh sách đã quét: {total_list_pages_scanned} | Bài viết duy nhất: {len(articles)}", flush=True)
    print(f"Tổng tệp phát hiện (đã khử trùng lặp URL): {len(manifest_rows)}", flush=True)
    print(f"Trạng thái: {json.dumps(by_status, ensure_ascii=False)}", flush=True)
    print(f"Tổng dung lượng lưu đĩa: {total_bytes / (1024 * 1024):.2f} MB", flush=True)
    print(f"Theo chuyên mục (thành công): {json.dumps(by_folder, ensure_ascii=False)}", flush=True)
    print(f"Theo định dạng (thành công): {json.dumps(by_ext, ensure_ascii=False)}", flush=True)
    return 0


SUPPORTED_INGEST_EXTENSIONS = {".pdf", ".docx", ".txt", ".xlsx", ".png", ".jpg", ".jpeg"}
MAX_INGEST_FILE_BYTES = 50 * 1024 * 1024


def import_manifest_offline(manifest_path: Path, stage_dir: Path) -> dict:
    """Validate an existing manifest offline into a PENDING_REVIEW staging package.

    Zero network calls, zero DB writes, zero modification to source files.
    Detects unsupported formats, oversized files, missing files, exact SHA-256 duplicates,
    and potential superseding versions sharing the same article_url or title stem.
    """
    rows = json.loads(manifest_path.read_text(encoding="utf-8"))
    source_root = manifest_path.parent
    stage_dir.mkdir(parents=True, exist_ok=True)

    seen_hashes: dict[str, str] = {}
    seen_titles: dict[str, list[str]] = {}
    staged: list[dict] = []
    skipped: list[dict] = []

    for row in rows:
        rel_path = row.get("local_path") or ""
        if not rel_path:
            skipped.append({"filename": row.get("filename", ""), "reason": "NO_LOCAL_PATH", "file_url": row.get("file_url", "")})
            continue
        fp = source_root / rel_path
        if not fp.exists() or not fp.is_file():
            skipped.append({"filename": row.get("filename", ""), "reason": "FILE_MISSING", "local_path": rel_path})
            continue
        ext = fp.suffix.lower()
        if ext not in SUPPORTED_INGEST_EXTENSIONS:
            skipped.append({"filename": fp.name, "reason": f"UNSUPPORTED_EXT:{ext or 'none'}", "local_path": rel_path})
            continue
        size = fp.stat().st_size
        if size <= 0:
            skipped.append({"filename": fp.name, "reason": "EMPTY_FILE", "local_path": rel_path})
            continue
        if size > MAX_INGEST_FILE_BYTES:
            skipped.append({"filename": fp.name, "reason": f"OVERSIZED:{size}", "local_path": rel_path})
            continue

        h = hashlib.sha256()
        with fp.open("rb") as fh:
            for block in iter(lambda: fh.read(65536), b""):
                h.update(block)
        digest = h.hexdigest()
        if digest in seen_hashes:
            skipped.append({
                "filename": fp.name,
                "reason": "DUPLICATE_CONTENT_HASH",
                "duplicate_of": seen_hashes[digest],
                "content_hash": digest,
            })
            continue
        seen_hashes[digest] = rel_path

        title_key = re.sub(r"\s+", " ", (row.get("article_title") or fp.stem).strip().lower())
        possible_supersedes = seen_titles.get(title_key, [])
        seen_titles.setdefault(title_key, []).append(digest)

        staged.append({
            "manifest_key": f"{row.get('category_code', '')}:{digest[:16]}",
            "local_path": rel_path,
            "filename": fp.name,
            "extension": ext,
            "size_bytes": size,
            "content_hash": digest,
            "article_title": row.get("article_title", ""),
            "article_url": row.get("article_url", ""),
            "file_url": row.get("file_url", ""),
            "folder": row.get("folder", ""),
            "workflow_status": "PENDING_REVIEW",
            "review_status": "NEEDS_REVIEW",
            "potential_version_group_hashes": list(possible_supersedes),
        })

    out_json = stage_dir / "staging_manifest.json"
    summary = {
        "source_manifest": str(manifest_path),
        "total_rows": len(rows),
        "staged_ready": len(staged),
        "skipped_count": len(skipped),
        "duplicate_count": sum(1 for s in skipped if s["reason"] == "DUPLICATE_CONTENT_HASH"),
        "potential_versions_count": sum(1 for st in staged if st["potential_version_group_hashes"]),
        "staged": staged,
        "skipped": skipped,
    }
    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Thu thập toàn bộ văn bản công khai từ vinhuni.edu.vn hoặc nhập manifest ngoại tuyến")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_DIR, help="Thư mục lưu tệp tải về")
    parser.add_argument("--concurrency", type=int, default=4, help="Số kết nối tải đồng thời (mặc định: 4)")
    parser.add_argument("--max-pages", type=int, default=None, help="Giới hạn số trang tối đa mỗi chuyên mục")
    parser.add_argument(
        "--categories",
        type=str,
        default=None,
        help="Lọc theo mã chuyên mục cách nhau bằng dấu phẩy (vd: c08.01,c19)",
    )
    parser.add_argument(
        "--import-manifest",
        type=Path,
        default=None,
        help="Chế độ NGOẠI TUYẾN: đọc manifest.json sẵn có và xuất vùng chờ duyệt PENDING_REVIEW (không gọi mạng).",
    )
    parser.add_argument(
        "--stage-dir",
        type=Path,
        default=Path("data/staging-import"),
        help="Thư mục xuất staging_manifest.json khi dùng --import-manifest.",
    )
    args = parser.parse_args()

    if args.import_manifest is not None:
        summary = import_manifest_offline(args.import_manifest, args.stage_dir)
        print(json.dumps({k: v for k, v in summary.items() if k not in {"staged", "skipped"}}, ensure_ascii=False, indent=2))
        return 0

    cat_filter = (
        {c.strip() for c in args.categories.split(",") if c.strip()} if args.categories else None
    )
    return asyncio.run(
        crawl_all(
            output_root=args.output,
            concurrency=args.concurrency,
            max_pages=args.max_pages,
            category_filter=cat_filter,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
