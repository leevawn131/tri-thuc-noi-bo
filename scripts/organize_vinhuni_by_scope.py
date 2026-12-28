#!/usr/bin/env python3
"""Organize crawled VinhUni documents into the 6 upload access scopes.

Reads data/vinhuni-docs/manifest.json without modifying data/vinhuni-docs/,
then rebuilds data/vinhuni-by-scope/ using hardlinks (0 extra disk space)
with automatic 100-file batch splitting (lot-01, lot-02, ...) and separates
unsupported/oversized files into _Khong-ho-tro-upload/.
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import unquote

SOURCE_ROOT = Path("data/vinhuni-docs")
TARGET_ROOT = Path("data/vinhuni-by-scope")
VALID_EXTS = {".pdf", ".docx", ".txt", ".xlsx", ".png", ".jpg", ".jpeg"}
MAX_FILE_BYTES = 50 * 1024 * 1024  # 50 MB
BATCH_SIZE = 100

SCOPES: list[tuple[str, str, str]] = [
    ("ALL", "01_Toan-truong-DH-Vinh", "Toàn trường ĐH Vinh"),
    ("PHONG_DAO_TAO", "02_Phong-Dao-tao", "Phòng Đào tạo"),
    ("PHONG_CT_HSSV", "03_Phong-CT-HSSV", "Phòng CT HSSV"),
    ("PHONG_KH_TC", "04_Phong-KH-TC", "Phòng KH-TC"),
    ("KHOA_VIEN", "05_Khoa-Vien", "Khoa / Viện"),
    ("ADMIN_ONLY", "06_Chi-Ban-Giam-hieu-Quan-tri", "Chỉ Ban Giám hiệu & Quản trị"),
]
SCOPE_META = {code: (folder_name, label) for code, folder_name, label in SCOPES}
UNSUPPORTED_DIR = "_Khong-ho-tro-upload"


def norm(text: str) -> str:
    """Lowercase, fold Vietnamese diacritics (including đ -> d), collapse spaces."""
    s = (text or "").lower().replace("đ", "d")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s).strip()


def has_any(text: str, patterns: list[str]) -> bool:
    return any(re.search(pat, text) for pat in patterns)


def classify(item: dict[str, Any]) -> tuple[str, str]:
    """Return (scope_code, human_readable_reason) for a manifest item."""
    folder = item.get("folder") or ""
    title = norm(item.get("article_title") or "")
    fname = norm(item.get("filename") or "")
    url = norm(unquote(item.get("file_url") or ""))
    text = f"{title} | {fname}"

    # 1. ISO procedures: filename encodes owning unit & procedure number
    if folder == "02_quy-trinh-iso":
        if has_any(fname, [r"\btccb\d*\b", r"\bqt0[678]\b"]):
            return "ADMIN_ONLY", "Quy trình ISO Phòng TCCB"
        if has_any(fname, [r"\bctct\b", r"\bcthssv\b", r"\bctsv\b", r"\bhssv\b", r"\bqt32\b"]):
            return "PHONG_CT_HSSV", "Quy trình ISO Phòng CTCT-HSSV"
        if has_any(
            fname,
            [
                r"\bkhtc\d*\b",
                r"\bptc\d*\b",
                r"\bqtdt\d*\b",
                r"\bcsvc\b",
                r"\bqttb\b",
                r"\bqt2[5-9]\b",
                r"\bqt3[3-7]\b",
            ],
        ):
            return "PHONG_KH_TC", "Quy trình ISO Phòng KH-TC / Quản trị"
        if has_any(
            fname,
            [
                r"\bdbcl\b",
                r"\bdt\b",
                r"\bgdtx\b",
                r"\bsdh\d*\b",
                r"\bncdttt\d*\b",
                r"\bqt09\b",
                r"\bqt1[5-9]\b",
                r"\bqt3[01]\b",
            ],
        ):
            return "PHONG_DAO_TAO", "Quy trình ISO Đào tạo / ĐBCL / SĐH"
        if has_any(
            fname,
            [
                r"\bkhcn\b",
                r"\bkhhtqt\b",
                r"\bhtqt\b",
                r"\bmnth\b",
                r"\bthsp\d*\b",
                r"\bthtn\b",
                r"\bqt05\b",
                r"\bqt2[0-4]\b",
                r"\bqt38\b",
            ],
        ):
            return "KHOA_VIEN", "Quy trình ISO KHCN / Trường Thực hành / Thí nghiệm"
        return "ALL", "Quy trình ISO chung / HC-TH"

    # 2. Public disclosure forms (Thông tư 36/2017 form numbering)
    if folder == "03_cong-khai":
        if re.search(r"bieu ?mau ?(?:so )?18b\b", fname):
            return "PHONG_CT_HSSV", "Biểu mẫu công khai 18B (tình hình việc làm / SV)"
        if re.search(r"bieu ?mau ?(?:so )?18[dhi]\b", fname):
            return "KHOA_VIEN", "Biểu mẫu công khai 18D/H/I (giáo trình, hội thảo, KHCN)"
        if re.search(r"bieu ?mau ?(?:so )?19(?:\.\d+)?\b", fname):
            return "PHONG_KH_TC", "Biểu mẫu công khai 19 (cơ sở vật chất)"
        if re.search(r"bieu ?mau ?(?:so )?20[a-z]*\b", fname):
            return "ADMIN_ONLY", "Biểu mẫu công khai 20 (đội ngũ giảng viên/cán bộ)"
        if re.search(r"bieu ?mau ?(?:so )?21(?:\.\d+)?\b", fname):
            return "PHONG_KH_TC", "Biểu mẫu công khai 21 (tài chính)"
        if re.search(r"bieu ?mau ?(?:so )?(?:17|18a|18k|18)\b", fname):
            return "PHONG_DAO_TAO", "Biểu mẫu công khai 17/18/18A/18K (chất lượng, quy mô, kiểm định)"

    # 3. ADMIN_ONLY: Ban Giám hiệu, Hội đồng trường, TCCB, Đảng ủy
    admin_re = [
        r"\bbo nhiem\b",
        r"\bquy hoach\b",
        r"\bvi tri viec lam\b",
        r"\bhoi dong truong\b",
        r"\bban giam hieu\b",
        r"\btuyen dung\b",
        r"\btuyen giang vien\b",
        r"\bthu hut va tuyen\b",
        r"\bcan bo quan ly\b",
        r"\bluan chuyen\b",
        r"\bchuc nang[, ]+nhiem vu\b",
        r"\bquy che lam viec\b",
        r"\bquy che to chuc va hoat dong cua truong\b",
        r"\bchien luoc phat trien\b",
        r"\bthanh tra\b",
        r"\bkiem tra noi bo\b",
        r"\bphong chong tham nhung\b",
        r"\bthuc hanh tiet kiem\b",
        r"\bcong tac dang\b",
        r"\bket nap dang\b",
        r"\bdang uy\b",
        r"\bdang vien\b",
        r"\bxep loai.*vien chuc\b",
        r"\bdanh gia.*vien chuc\b",
        r"\bthi dua[, ]+khen thuong\b",
        r"\bnang bac luong\b",
        r"\bngach vien chuc\b",
        r"\bcdnn\b",
        r"\bchuc danh nghe nghiep\b",
        r"\bchuc danh giao su\b",
        r"\bpho giao su\b",
        r"\bgs\b.*\bpgs\b",
        r"\bco cau to chuc\b",
        r"\bthanh lap[, ]+to chuc lai\b",
        r"\bgiai the\b",
        r"\bke khai tai san\b",
        r"\bky hop dong giang vien\b",
        r"\bquan ly vien chuc\b",
        r"\bdoi ngu giang vien\b",
        r"\bdoi ngu can bo\b",
        r"\bdoi ngu nha giao\b",
        r"\bcong khai.*doi ngu\b",
        r"\bxet sang kien\b",
        r"\bsang kien nam\b",
    ]
    if "/tccb/" in url or "/danguy/" in url or has_any(text, admin_re):
        return "ADMIN_ONLY", "Quản trị / BGH / TCCB / Đảng ủy"

    # 4. Guard academic major / training program before PHONG_KH_TC
    #    (avoids misrouting e.g. "mở ngành Công nghệ tài chính")
    training_guard_re = [
        r"\bmo nganh\b",
        r"\bde an mo nganh\b",
        r"\bchuong trinh dao tao\b",
        r"\bde an tuyen sinh\b",
        r"\btuyen sinh\b",
        r"\bquy che dao tao\b",
        r"\bdao tao trinh do\b",
        r"\bdao tao sau dai hoc\b",
    ]
    if has_any(text, training_guard_re):
        return "PHONG_DAO_TAO", "Đào tạo / mở ngành / tuyển sinh"

    # 5. PHONG_KH_TC: Tài chính, học phí, dự toán, đấu thầu/đấu giá, CSVC
    khtc_re = [
        r"\bcong khai tai chinh\b",
        r"\bve tai chinh\b",
        r"\btai chinh cua csgd\b",
        r"\btai chinh\b",
        r"\bhoc phi\b",
        r"\bngan sach\b",
        r"\bdu toan\b",
        r"\bquyet toan\b",
        r"\bchi tieu noi bo\b",
        r"\btai san cong\b",
        r"\bdau thau\b",
        r"\bdau gia\b",
        r"\bmua sam\b",
        r"\bkinh phi\b",
        r"\bthu chi\b",
        r"\ble phi\b",
        r"\bdinh muc chi\b",
        r"\bthu lao\b",
        r"\bphu cap\b",
        r"\btien luong\b",
        r"\bco so vat chat\b",
        r"\btrang thiet bi\b",
        r"\bdau tu xay dung\b",
        r"\bsua chua\b",
        r"\bkho bac\b",
        r"\bthue tncn\b",
        r"\bthue thu nhap\b",
        r"\bmien[, ]+giam hoc phi\b",
        r"\bho tro chi phi\b",
        r"\bmuc thu\b",
        r"\bthu tien\b",
        r"\bthanh toan\b",
        r"\bkhtc\b",
        r"\bkh-tc\b",
        r"\bdien tich dat\b",
    ]
    if has_any(text, khtc_re):
        return "PHONG_KH_TC", "Tài chính / học phí / dự toán / đấu thầu / CSVC"

    # 6. PHONG_CT_HSSV: Công tác HSSV, học bổng, rèn luyện, KTX, việc làm SV
    hssv_re = [
        r"\bcong tac sinh vien\b",
        r"\bcong tac hoc sinh\b",
        r"\bcong tac nguoi hoc\b",
        r"\bhoc bong\b",
        r"\bdiem ren luyen\b",
        r"\bren luyen\b",
        r"\bky tuc xa\b",
        r"\bbao hiem y te\b",
        r"\bbhyt\b",
        r"\bshcd\b",
        r"\bsinh hoat cong dan\b",
        r"\bdoi thoai.*sinh vien\b",
        r"\bhoi nghi dan chu cac lop\b",
        r"\bsinh vien xuat sac\b",
        r"\btuyen duong sinh vien\b",
        r"\bsinh vien 5 tot\b",
        r"\bsinh vien tieu bieu\b",
        r"\bngoai tru\b",
        r"\bnoi tru\b",
        r"\bcthssv\b",
        r"\bct-hssv\b",
        r"\bhssv\b",
        r"\bdoan thanh nien\b",
        r"\bhoi sinh vien\b",
        r"\bviec lam sinh vien\b",
        r"\bngay hoi viec lam\b",
        r"\bhuong nghiep\b",
        r"\bkhoi nghiep\b",
        r"\bho tro sinh vien\b",
        r"\bkham suc khoe\b",
        r"\bthe sinh vien\b",
        r"\bco van hoc tap\b",
        r"\btu van tam ly\b",
        r"\bky luat sinh vien\b",
        r"\bkhen thuong sinh vien\b",
        r"\bnhap hoc\b",
        r"\btro cap xa hoi\b",
        r"\bvay von\b",
        r"\bchinh sach.*sinh vien\b",
        r"\btinh hinh viec lam\b",
        r"\bsinh vien tot nghiep co viec lam\b",
        r"\bcong khai.*viec lam\b",
    ]
    if has_any(text, hssv_re):
        return "PHONG_CT_HSSV", "Công tác HSSV / học bổng / rèn luyện / KTX"

    # 7. PHONG_DAO_TAO: Đào tạo, khảo thí, chứng chỉ, tốt nghiệp, SĐH, ĐBCL
    daotao_re = [
        r"\bdao tao\b",
        r"\bhoc phan\b",
        r"\btin chi\b",
        r"\bdang ky hoc\b",
        r"\blich thi\b",
        r"\bxet tot nghiep\b",
        r"\bcong nhan tot nghiep\b",
        r"\btot nghiep\b",
        r"\btrao bang\b",
        r"\bvan bang\b",
        r"\bchung chi\b",
        r"\bngoai ngu\b",
        r"\btin hoc\b",
        r"\bvstep\b",
        r"\bhsk\b",
        r"\btocfl\b",
        r"\bielts\b",
        r"\btieng anh\b",
        r"\btieng trung\b",
        r"\btieng phap\b",
        r"\btieng hoa\b",
        r"\bsau dai hoc\b",
        r"\bthac si\b",
        r"\btien si\b",
        r"\bnghien cuu sinh\b",
        r"\bcao hoc\b",
        r"\bdao tao lien thong\b",
        r"\bvua lam vua hoc\b",
        r"\bnganh 2\b",
        r"\bchuong trinh thu hai\b",
        r"\bthuc tap\b",
        r"\bkhoa luan\b",
        r"\bluan van\b",
        r"\bluan an\b",
        r"\bdo an tot nghiep\b",
        r"\bchuan dau ra\b",
        r"\bkhao thi\b",
        r"\bkiem dinh chat luong\b",
        r"\bbao dam chat luong\b",
        r"\bdbcl\b",
        r"\bgiang day\b",
        r"\bday hoc\b",
        r"\bthoi khoa bieu\b",
        r"\bhoc vu\b",
        r"\bbo sung kien thuc\b",
        r"\bon thi\b",
        r"\bket qua hoc tap\b",
        r"\bcong khai chat luong\b",
        r"\bchat luong giao duc\b",
        r"\bquy mo dao tao\b",
        r"\bxet tuyen\b",
        r"\bdiem chuan\b",
        r"\bchi tieu\b",
        r"\bmo lop\b",
        r"\bboi duong\b",
        r"\bgiang vien chu tri\b",
        r"\bkiem tra.*nang luc\b",
        r"\bthi danh gia\b",
        r"\bky thi\b",
        r"\bto chuc thi\b",
        r"\btu danh gia\b",
        r"\bkiem dinh\b",
    ]
    if has_any(text, daotao_re):
        return "PHONG_DAO_TAO", "Đào tạo / khảo thí / chứng chỉ / tốt nghiệp / ĐBCL"

    # 8. KHOA_VIEN: KHCN, đề tài, công bố quốc tế, HTQT, Tạp chí KH, Trường/Viện
    khoavien_re = [
        r"\bkhoa hoc\b",
        r"\bkhcn\b",
        r"\bkh&cn\b",
        r"\bnghien cuu khoa hoc\b",
        r"\bnckh\b",
        r"\bde tai\b",
        r"\bbai bao\b",
        r"\bscopus\b",
        r"\bwos\b",
        r"\bcong bo quoc te\b",
        r"\bcong bo khoa hoc\b",
        r"\bsang che\b",
        r"\bgiai phap huu ich\b",
        r"\bgiong cay trong\b",
        r"\bhoi thao\b",
        r"\bhoi nghi khoa hoc\b",
        r"\btap chi khoa hoc\b",
        r"\bgiao trinh\b",
        r"\bsach chuyen khao\b",
        r"\bhop tac quoc te\b",
        r"\bhtqt\b",
        r"\bkhhtqt\b",
        r"\bphong thi nghiem\b",
        r"\btruong su pham\b",
        r"\btruong kinh te\b",
        r"\btruong ky thuat\b",
        r"\btruong khoa hoc\b",
        r"\bvien nghien cuu\b",
        r"\bvien nong nghiep\b",
        r"\bvien su pham\b",
        r"\bvien cong nghe\b",
        r"\bdu an nghien cuu\b",
        r"\bnhiem vu khcn\b",
        r"\btham dinh cong trinh\b",
        r"\bdoi moi sang tao\b",
        r"\bso huu tri tue\b",
        r"\bchuyen giao cong nghe\b",
        r"\bra nuoc ngoai\b",
        r"\bdoan ra\b",
        r"\bdoan vao\b",
    ]
    if folder == "05_van-ban-bieu-mau-khcn" or "/khhtqt/" in url or has_any(text, khoavien_re):
        return "KHOA_VIEN", "Khoa / Viện / KHCN / HTQT / Tạp chí KH"

    # 9. Default: Toàn trường ĐH Vinh
    return "ALL", "Văn bản chung toàn trường / thông báo / công đoàn"


def unique_dest_path(dest_dir: Path, filename: str) -> Path:
    candidate = dest_dir / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    idx = 2
    while True:
        alt = dest_dir / f"{stem}_{idx}{suffix}"
        if not alt.exists():
            return alt
        idx += 1


def link_or_copy(src: Path, dst: Path) -> str:
    try:
        os.link(src, dst)
        return "hardlink"
    except OSError:
        shutil.copy2(src, dst)
        return "copy"


def main() -> None:
    manifest_path = SOURCE_ROOT / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Không tìm thấy {manifest_path}")

    items: list[dict[str, Any]] = json.loads(manifest_path.read_text(encoding="utf-8"))

    ready_by_scope: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unsupported: list[dict[str, Any]] = []
    missing_count = 0

    for item in items:
        rel = item.get("local_path") or ""
        if not rel:
            missing_count += 1
            continue
        src = SOURCE_ROOT / rel
        if not src.exists() or not src.is_file():
            missing_count += 1
            continue

        ext = src.suffix.lower()
        size = src.stat().st_size
        enriched = {**item, "_src": src, "_ext": ext, "_size": size}

        if ext not in VALID_EXTS:
            enriched["_status"] = "UNSUPPORTED_EXT"
            enriched["_reason"] = f"Định dạng {ext or '(không đuôi)'} chưa hỗ trợ upload"
            unsupported.append(enriched)
        elif size <= 0:
            enriched["_status"] = "EMPTY_FILE"
            enriched["_reason"] = "Tệp rỗng (0 bytes)"
            unsupported.append(enriched)
        elif size > MAX_FILE_BYTES:
            enriched["_status"] = "OVERSIZED"
            enriched["_reason"] = f"Dung lượng {size / (1024 * 1024):.1f} MB vượt giới hạn 50 MB"
            unsupported.append(enriched)
        else:
            scope_code, reason = classify(item)
            enriched["_status"] = "READY"
            enriched["_scope"] = scope_code
            enriched["_reason"] = reason
            ready_by_scope[scope_code].append(enriched)

    # Rebuild TARGET_ROOT cleanly without touching SOURCE_ROOT
    if TARGET_ROOT.exists():
        shutil.rmtree(TARGET_ROOT)
    TARGET_ROOT.mkdir(parents=True, exist_ok=True)

    summary_rows: list[dict[str, str]] = []
    link_modes: Counter[str] = Counter()
    lot_summary: dict[str, list[tuple[str, int]]] = {}

    for scope_code, folder_name, label in SCOPES:
        entries = sorted(
            ready_by_scope.get(scope_code, []),
            key=lambda e: (e.get("folder") or "", e["_src"].name.lower()),
        )
        scope_dir = TARGET_ROOT / folder_name
        scope_dir.mkdir(parents=True, exist_ok=True)
        lot_summary[scope_code] = []

        if len(entries) <= BATCH_SIZE:
            for e in entries:
                dst = unique_dest_path(scope_dir, e["_src"].name)
                link_modes[link_or_copy(e["_src"], dst)] += 1
                summary_rows.append(
                    {
                        "scope_code": scope_code,
                        "scope_label": label,
                        "target_path": str(dst.relative_to(TARGET_ROOT)),
                        "status": e["_status"],
                        "reason": e["_reason"],
                        "size_mb": f"{e['_size'] / (1024 * 1024):.2f}",
                        "source_folder": e.get("folder") or "",
                        "article_title": e.get("article_title") or "",
                        "source_path": str(e["_src"].relative_to(SOURCE_ROOT)),
                    }
                )
            if entries:
                lot_summary[scope_code].append((folder_name, len(entries)))
        else:
            for lot_idx, start in enumerate(range(0, len(entries), BATCH_SIZE), start=1):
                chunk = entries[start : start + BATCH_SIZE]
                lot_dir = scope_dir / f"lot-{lot_idx:02d}"
                lot_dir.mkdir(parents=True, exist_ok=True)
                for e in chunk:
                    dst = unique_dest_path(lot_dir, e["_src"].name)
                    link_modes[link_or_copy(e["_src"], dst)] += 1
                    summary_rows.append(
                        {
                            "scope_code": scope_code,
                            "scope_label": label,
                            "target_path": str(dst.relative_to(TARGET_ROOT)),
                            "status": e["_status"],
                            "reason": e["_reason"],
                            "size_mb": f"{e['_size'] / (1024 * 1024):.2f}",
                            "source_folder": e.get("folder") or "",
                            "article_title": e.get("article_title") or "",
                            "source_path": str(e["_src"].relative_to(SOURCE_ROOT)),
                        }
                    )
                lot_summary[scope_code].append((f"{folder_name}/lot-{lot_idx:02d}", len(chunk)))

    if unsupported:
        unsup_dir = TARGET_ROOT / UNSUPPORTED_DIR
        unsup_dir.mkdir(parents=True, exist_ok=True)
        for e in sorted(unsupported, key=lambda x: (x["_status"], x["_src"].name.lower())):
            dst = unique_dest_path(unsup_dir, e["_src"].name)
            link_modes[link_or_copy(e["_src"], dst)] += 1
            summary_rows.append(
                {
                    "scope_code": "UNSUPPORTED",
                    "scope_label": "Không hỗ trợ upload trực tiếp",
                    "target_path": str(dst.relative_to(TARGET_ROOT)),
                    "status": e["_status"],
                    "reason": e["_reason"],
                    "size_mb": f"{e['_size'] / (1024 * 1024):.2f}",
                    "source_folder": e.get("folder") or "",
                    "article_title": e.get("article_title") or "",
                    "source_path": str(e["_src"].relative_to(SOURCE_ROOT)),
                }
            )

    # Write UTF-8 BOM CSV for Excel/LibreOffice Vietnamese readability
    csv_path = TARGET_ROOT / "mapping-summary.csv"
    fieldnames = [
        "scope_code",
        "scope_label",
        "target_path",
        "status",
        "reason",
        "size_mb",
        "source_folder",
        "article_title",
        "source_path",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(summary_rows)

    # Write upload guide README.txt
    readme_lines = [
        "HƯỚNG DẪN UPLOAD NHANH TÀI LIỆU ĐẠI HỌC VINH THEO PHẠM VI",
        "=" * 62,
        f"Tổng số file nguồn hợp lệ đã phân loại: {sum(len(v) for v in ready_by_scope.values())} file",
        f"Tổng số file tách riêng (không hỗ trợ/vượt 50MB): {len(unsupported)} file",
        f"Giới hạn hiện tại của hệ thống: tối đa {BATCH_SIZE} file/lần, ≤ 50 MB/file.",
        "Lưu ý: các file trong thư mục này dùng hardlink từ data/vinhuni-docs/ (không tốn thêm dung lượng).",
        "",
        "ÁNH XẠ THƯ MỤC -> MỤC TRONG DROPDOWN 'Phạm vi đơn vị / người dùng được xem':",
        "-" * 62,
    ]
    for scope_code, folder_name, label in SCOPES:
        total_scope = len(ready_by_scope.get(scope_code, []))
        lots = lot_summary.get(scope_code, [])
        readme_lines.append(f"- {folder_name}/  ->  Chọn: \"{label}\"  ({total_scope} file)")
        for lot_rel, cnt in lots:
            if lot_rel != folder_name:
                readme_lines.append(f"    • {lot_rel}/  ({cnt} file)")
    if unsupported:
        readme_lines.append(
            f"- {UNSUPPORTED_DIR}/  ->  KHÔNG upload trực tiếp ({len(unsupported)} file: .doc/.xls/.rar/.zip hoặc > 50MB)"
        )
    readme_lines.extend(
        [
            "",
            "Mỗi lần mở modal 'Tải tài liệu mới':",
            "1. Chọn đúng 'Phạm vi đơn vị / người dùng được xem' tương ứng với thư mục.",
            "2. Vào thư mục (hoặc từng lot-01, lot-02...), bấm Ctrl+A rồi kéo thả hoặc chọn tệp.",
            "3. Bấm 'Lưu & cho AI học'.",
            "",
            "Chi tiết phân loại từng file: mapping-summary.csv (mở được trực tiếp bằng Excel/LibreOffice).",
            "",
        ]
    )
    (TARGET_ROOT / "README.txt").write_text("\n".join(readme_lines), encoding="utf-8")

    # Console summary
    print(f"Manifest entries: {len(items)} (missing/failed downloads: {missing_count})")
    print(f"Link modes: {dict(link_modes)}")
    print("\nPhân bổ theo 6 phạm vi (READY):")
    for scope_code, folder_name, label in SCOPES:
        cnt = len(ready_by_scope.get(scope_code, []))
        lots = ", ".join(f"{Path(rel).name}:{n}" for rel, n in lot_summary.get(scope_code, []))
        print(f"  {folder_name:32s} | {label:30s} | {cnt:3d} file | {lots}")
    print(f"  {UNSUPPORTED_DIR:32s} | {'Không hỗ trợ / >50MB':30s} | {len(unsupported):3d} file")
    print(f"TOTAL LINKED: {len(summary_rows)} file")
    print(f"Output dir  : {TARGET_ROOT.resolve()}")


if __name__ == "__main__":
    main()
