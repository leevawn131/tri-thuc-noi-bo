#!/usr/bin/env python3
"""Seed realistic Vietnamese demo documents through the live API Gateway."""

from io import BytesIO
import os
import sys
import time
from docx import Document as DocxDocument
import httpx
from PIL import Image, ImageDraw, ImageFont

API_URL = os.getenv("KNOWDESK_API_URL", "http://localhost:8000/api").rstrip("/")
ADMIN_EMAIL = os.getenv("DEMO_ADMIN_EMAIL", "minh.anh@knowdesk.vn")
ADMIN_PASSWORD = os.getenv("DEMO_ADMIN_PASSWORD", "Admin@123")


def build_docx_policy() -> bytes:
    doc = DocxDocument()
    doc.add_heading("Thời hạn đổi trả tiêu chuẩn", level=1)
    doc.add_paragraph(
        "Khách hàng được đổi sản phẩm mới hoặc hoàn tiền miễn phí trong vòng 7 ngày kể từ ngày nhận hàng thành công, "
        "áp dụng cho toàn bộ đơn hàng mua tại cửa hàng và trực tuyến."
    )
    doc.add_heading("Điều kiện sản phẩm nguyên vẹn", level=1)
    doc.add_paragraph(
        "Sản phẩm đổi trả cần còn nguyên tem niêm phong, đầy đủ phụ kiện đi kèm, hộp đựng ban đầu và chưa có dấu hiệu đã qua sử dụng."
    )
    doc.add_heading("Trường hợp mất hóa đơn giấy", level=1)
    doc.add_paragraph(
        "Trường hợp khách hàng thất lạc hóa đơn giấy, nhân viên CSKH thực hiện tra cứu mã đơn hàng qua số điện thoại đặt hàng "
        "hoặc tin nhắn SMS/Email xác nhận. Nếu khớp thông tin và còn trong hạn 7 ngày, khách hàng vẫn được đổi trả bình thường. "
        "Nhân viên chụp lại màn hình tin nhắn xác nhận và đính kèm vào phiếu đổi trả."
    )
    doc.add_heading("Hủy đơn khi đang giao hàng", level=1)
    doc.add_paragraph(
        "Nếu khách hàng yêu cầu hủy đơn khi đang giao hàng, nhân viên CSKH liên hệ đơn vị vận chuyển chuyển hoàn. "
        "Tiền đã thanh toán trực tuyến sẽ được hoàn về tài khoản gốc trong 3-5 ngày làm việc sau khi kho xác nhận nhận lại hàng."
    )
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def build_warranty_txt() -> bytes:
    text = (
        "1. Thời gian bảo hành máy lọc không khí & gia dụng\n"
        "Máy lọc không khí, robot hút bụi và các thiết bị điện gia dụng chính hãng được bảo hành 24 tháng đối với động cơ "
        "và 12 tháng đối với linh kiện điện tử tại tất cả trung tâm bảo hành ủy quyền.\n\n"
        "2. Kích hoạt bảo hành điện tử\n"
        "Khách hàng chỉ cần cung cấp số điện thoại mua hàng hoặc số seri trên thân máy để nhân viên CSKH kiểm tra thời hạn bảo hành điện tử "
        "mà không cần phiếu bảo hành giấy."
    )
    return text.encode("utf-8")


def build_delay_scan_png() -> bytes:
    img = Image.new("RGB", (1320, 440), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font_candidates = [
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/tahoma.ttf",
    ]
    font_path = next((p for p in font_candidates if os.path.exists(p)), None)
    font = ImageFont.truetype(font_path, 30) if font_path else ImageFont.load_default()
    lines = [
        "KỊCH BẢN XIN LỖI KHI GIAO HÀNG TRỄ HẸN",
        "Bước 1: Xin lỗi chân thành và nhận trách nhiệm, không đổ lỗi đối tác vận chuyển.",
        "Bước 2: Thông báo mốc thời gian giao dự kiến mới trong vòng 24 giờ.",
        "Bước 3: Tặng mã giảm giá 50.000 đồng cho đơn hàng tiếp theo nếu trễ quá 48 giờ.",
    ]
    y = 45
    for line in lines:
        draw.text((40, y), line, fill=(15, 15, 15), font=font)
        y += 75
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def build_admin_only_txt() -> bytes:
    text = (
        "1. Hạn mức phê duyệt hoàn tiền ngoại lệ của Trưởng nhóm\n"
        "Trưởng nhóm CSKH và Quản trị viên được phép duyệt hoàn tiền ngoại lệ tối đa 2.000.000 VNĐ/đơn hàng "
        "mà không cần chờ ký duyệt từ Phòng Tài chính.\n\n"
        "2. Chỉ tiêu thưởng KPI quý\n"
        "Mức thưởng KPI quý của bộ phận CSKH dựa trên tỷ lệ hài lòng khách hàng CSAT đạt từ 92% trở lên."
    )
    return text.encode("utf-8")


def wait_indexed(client: httpx.Client, headers: dict, doc_id: str, title: str) -> None:
    for _ in range(60):
        resp = client.get(f"{API_URL}/documents/{doc_id}", headers=headers)
        resp.raise_for_status()
        status_val = resp.json()["status"]
        if status_val == "INDEXED":
            print(f"  [INDEXED] {title} (ocrUsed={resp.json()['ocrUsed']})")
            return
        if status_val == "FAILED":
            print(f"  [FAILED]  {title}: {resp.json().get('errorMessage')}", file=sys.stderr)
            return
        time.sleep(1.5)
    print(f"  [TIMEOUT] {title}", file=sys.stderr)


def main() -> int:
    with httpx.Client(timeout=60.0) as client:
        login_resp = client.post(
            f"{API_URL}/auth/login",
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        login_resp.raise_for_status()
        token = login_resp.json()["accessToken"]
        headers = {"Authorization": f"Bearer {token}"}

        existing = client.get(f"{API_URL}/documents", headers=headers).json()
        existing_titles = {doc["title"] for doc in existing}

        samples = [
            (
                "Chính sách đổi trả & hoàn tiền 2026.docx",
                "chinh-sach-doi-tra-2026.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "Đổi trả & Hoàn tiền",
                "ALL",
                "false",
                build_docx_policy(),
            ),
            (
                "Quy trình bảo hành thiết bị gia dụng.txt",
                "quy-trinh-bao-hanh.txt",
                "text/plain",
                "Bảo hành",
                "ALL",
                "false",
                build_warranty_txt(),
            ),
            (
                "Kịch bản trả lời khiếu nại giao chậm (OCR).png",
                "kich-ban-giao-cham-ocr.png",
                "image/png",
                "Kịch bản tư vấn",
                "PHONG_CT_HSSV",
                "true",
                build_delay_scan_png(),
            ),
            (
                "Chính sách thưởng KPI & ngân sách CSKH 2026.txt",
                "chinh-sach-kpi-noi-bo.txt",
                "text/plain",
                "Nội bộ quản trị",
                "ADMIN_ONLY",
                "false",
                build_admin_only_txt(),
            ),
        ]

        uploaded = []
        for title, fname, mime, cat, scope, needs_ocr, content in samples:
            if title in existing_titles:
                print(f"  [SKIP]    {title} (already exists)")
                continue
            resp = client.post(
                f"{API_URL}/documents/upload",
                headers=headers,
                data={
                    "title": title,
                    "category": cat,
                    "access_scope": scope,
                    "needs_ocr": needs_ocr,
                },
                files={"file": (fname, content, mime)},
            )
            resp.raise_for_status()
            doc = resp.json()
            print(f"  [UPLOADED] {title} -> id={doc['id']}")
            uploaded.append((doc["id"], title))

        for doc_id, title in uploaded:
            wait_indexed(client, headers, doc_id, title)

    print("Demo seeding complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
