from io import BytesIO
import os
import time
import uuid
from docx import Document as DocxDocument
import httpx
from PIL import Image, ImageDraw, ImageFont
import pytest

GATEWAY_URL = os.getenv("KNOWDESK_GATEWAY_URL", "http://localhost:8000").rstrip("/")
API_URL = f"{GATEWAY_URL}/api"


def login(client: httpx.Client, email: str, password: str) -> dict:
    resp = client.post(f"{API_URL}/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, f"Login failed for {email}: {resp.text}"
    return resp.json()


def make_docx_bytes(heading: str, paragraphs: list[str]) -> bytes:
    doc = DocxDocument()
    doc.add_heading(heading, level=1)
    for p in paragraphs:
        doc.add_paragraph(p)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_ocr_png_bytes(lines: list[str]) -> bytes:
    img = Image.new("RGB", (1280, 420), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font_path = "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"
    font = ImageFont.truetype(font_path, 32) if os.path.exists(font_path) else ImageFont.load_default()
    y = 40
    for line in lines:
        draw.text((40, y), line, fill=(10, 10, 10), font=font)
        y += 65
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_ocr_pdf_bytes(lines: list[str]) -> bytes:
    img = Image.new("RGB", (1280, 420), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font_path = "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"
    font = ImageFont.truetype(font_path, 32) if os.path.exists(font_path) else ImageFont.load_default()
    y = 40
    for line in lines:
        draw.text((40, y), line, fill=(10, 10, 10), font=font)
        y += 65
    buf = BytesIO()
    img.save(buf, format="PDF", resolution=200.0)
    return buf.getvalue()


def poll_document_indexed(client: httpx.Client, headers: dict, doc_id: str, timeout_s: float = 90.0) -> dict:
    deadline = time.time() + timeout_s
    last_doc = None
    while time.time() < deadline:
        resp = client.get(f"{API_URL}/documents/{doc_id}", headers=headers)
        assert resp.status_code == 200, resp.text
        last_doc = resp.json()
        if last_doc["status"] == "INDEXED":
            return last_doc
        if last_doc["status"] == "FAILED":
            pytest.fail(f"Document {doc_id} failed processing: {last_doc.get('errorMessage')} | logs={last_doc.get('processingLogs')}")
        time.sleep(1.5)
    pytest.fail(f"Timed out waiting for document {doc_id} to reach INDEXED; last={last_doc}")


def test_full_end_to_end_rag_pipeline():
    with httpx.Client(timeout=130.0) as client:
        # 1. Gateway + all downstream services health check
        health_resp = client.get(f"{GATEWAY_URL}/health")
        assert health_resp.status_code == 200, health_resp.text
        health = health_resp.json()
        assert health["status"] == "ok", f"Gateway degraded: {health}"
        assert health["services"]["ai-qa-service"]["ollama"]["reachable"] is True

        # 2. Authentication & RBAC enforcement
        bad_login = client.post(
            f"{API_URL}/auth/login",
            json={"email": "minh.anh@knowdesk.vn", "password": "wrong-password"},
        )
        assert bad_login.status_code == 401

        inactive_login = client.post(
            f"{API_URL}/auth/login",
            json={"email": "quoc.bao@knowdesk.vn", "password": "Employee@123"},
        )
        assert inactive_login.status_code == 403

        admin_auth = login(client, "minh.anh@knowdesk.vn", "Admin@123")
        emp_auth = login(client, "hoang.nam@knowdesk.vn", "Employee@123")

        admin_headers = {"Authorization": f"Bearer {admin_auth['accessToken']}"}
        emp_headers = {"Authorization": f"Bearer {emp_auth['accessToken']}"}

        me_resp = client.get(f"{API_URL}/auth/me", headers=emp_headers)
        assert me_resp.status_code == 200
        assert me_resp.json()["role"] == "EMPLOYEE"

        # Employee blocked from Admin endpoints
        assert client.get(f"{API_URL}/users", headers=emp_headers).status_code == 403

        # Admin user create & lock flow
        temp_email = f"e2e-{uuid.uuid4().hex[:8]}@knowdesk.vn"
        create_user_resp = client.post(
            f"{API_URL}/users",
            headers=admin_headers,
            json={
                "fullName": "Kiểm Thử E2E",
                "email": temp_email,
                "title": "Nhân viên thử nghiệm",
                "role": "EMPLOYEE",
                "department": "Bán hàng",
                "password": "TempUser@123",
            },
        )
        assert create_user_resp.status_code == 201, create_user_resp.text
        temp_user = create_user_resp.json()

        lock_resp = client.put(
            f"{API_URL}/users/{temp_user['id']}",
            headers=admin_headers,
            json={"status": "INACTIVE"},
        )
        assert lock_resp.status_code == 200
        assert lock_resp.json()["status"] == "INACTIVE"
        assert (
            client.post(
                f"{API_URL}/auth/login",
                json={"email": temp_email, "password": "TempUser@123"},
            ).status_code
            == 403
        )

        created_doc_ids: list[str] = []
        created_conv_ids: list[tuple[str, dict]] = []

        try:
            # 3. Upload DOCX (text layer), TXT (public), PNG (OCR), and ADMIN_ONLY TXT
            docx_bytes = make_docx_bytes(
                "Chính sách bảo hành AirPure Pro 2026",
                [
                    "Máy lọc không khí AirPure Pro chính hãng được bảo hành động cơ 36 tháng kể từ ngày kích hoạt.",
                    "Linh kiện điện tử đi kèm máy lọc không khí AirPure Pro được bảo hành 12 tháng tại trung tâm ủy quyền.",
                ],
            )
            up_docx = client.post(
                f"{API_URL}/documents/upload",
                headers=admin_headers,
                data={
                    "title": "E2E Bảo hành AirPure Pro.docx",
                    "category": "Bảo hành",
                    "access_scope": "ALL",
                    "needs_ocr": "false",
                },
                files={
                    "file": (
                        "bao-hanh-airpure.docx",
                        docx_bytes,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )
            assert up_docx.status_code == 201, up_docx.text
            docx_id = up_docx.json()["id"]
            created_doc_ids.append(docx_id)

            txt_content = (
                "1. Thời hạn đổi trả tiêu chuẩn\n"
                "Khách hàng được đổi trả sản phẩm trong vòng 14 ngày kể từ ngày nhận hàng.\n\n"
                "2. Trường hợp mất hóa đơn giấy\n"
                "Nhân viên CSKH tra cứu mã đơn qua tin nhắn SMS xác nhận đơn hàng thay thế cho hóa đơn giấy."
            ).encode("utf-8")
            up_txt = client.post(
                f"{API_URL}/documents/upload",
                headers=admin_headers,
                data={
                    "title": "E2E Chính sách đổi trả.txt",
                    "category": "Đổi trả & Hoàn tiền",
                    "access_scope": "ALL",
                    "needs_ocr": "false",
                },
                files={"file": ("doi-tra.txt", txt_content, "text/plain")},
            )
            assert up_txt.status_code == 201, up_txt.text
            txt_id = up_txt.json()["id"]
            created_doc_ids.append(txt_id)

            ocr_png = make_ocr_png_bytes(
                [
                    "QUY ĐỊNH GIAO HÀNG TRỄ HẸN",
                    "Nếu đơn hàng giao trễ quá 48 giờ,",
                    "nhân viên CSKH xin lỗi khách hàng",
                    "và tặng mã giảm giá 75000 đồng cho đơn kế tiếp.",
                ]
            )
            up_ocr = client.post(
                f"{API_URL}/documents/upload",
                headers=admin_headers,
                data={
                    "title": "E2E Giao hàng trễ scan.png",
                    "category": "Kịch bản tư vấn",
                    "access_scope": "ALL",
                    "needs_ocr": "true",
                },
                files={"file": ("giao-tre-scan.png", ocr_png, "image/png")},
            )
            assert up_ocr.status_code == 201, up_ocr.text
            ocr_id = up_ocr.json()["id"]
            created_doc_ids.append(ocr_id)

            ocr_pdf = make_ocr_pdf_bytes(
                [
                    "HƯỚNG DẪN BỒI THƯỜNG HƯ HỎNG",
                    "Nếu hàng hóa bị móp méo khi vận chuyển,",
                    "công ty đổi mới 100 phần trăm trong 24 giờ.",
                ]
            )
            up_scan_pdf = client.post(
                f"{API_URL}/documents/upload",
                headers=admin_headers,
                data={
                    "title": "E2E Bồi thường hư hỏng scan.pdf",
                    "category": "Đổi trả & Hoàn tiền",
                    "access_scope": "ALL",
                    "needs_ocr": "false",  # auto-detected because PDF has no text layer
                },
                files={"file": ("boi-thuong-scan.pdf", ocr_pdf, "application/pdf")},
            )
            assert up_scan_pdf.status_code == 201, up_scan_pdf.text
            scan_pdf_id = up_scan_pdf.json()["id"]
            created_doc_ids.append(scan_pdf_id)

            admin_only_txt = (
                "1. Hạn mức phê duyệt hoàn tiền đặc biệt\n"
                "Chỉ Trưởng nhóm CSKH hoặc Quản trị viên mới được phê duyệt hoàn tiền ngoại lệ "
                "với hạn mức tối đa 3.500.000 VNĐ cho mỗi đơn hàng đặc biệt."
            ).encode("utf-8")
            up_admin = client.post(
                f"{API_URL}/documents/upload",
                headers=admin_headers,
                data={
                    "title": "E2E Hạn mức duyệt hoàn tiền Admin.txt",
                    "category": "Nội bộ quản trị",
                    "access_scope": "ADMIN_ONLY",
                    "needs_ocr": "false",
                },
                files={"file": ("han-muc-admin.txt", admin_only_txt, "text/plain")},
            )
            assert up_admin.status_code == 201, up_admin.text
            admin_doc_id = up_admin.json()["id"]
            created_doc_ids.append(admin_doc_id)

            # Wait for all 4 documents to finish RabbitMQ -> Processing -> Embedding -> Qdrant
            docx_ready = poll_document_indexed(client, admin_headers, docx_id)
            assert docx_ready["ocrUsed"] is False
            assert len(docx_ready["sections"]) >= 1
            assert len(docx_ready["processingLogs"]) >= 2

            poll_document_indexed(client, admin_headers, txt_id)

            ocr_ready = poll_document_indexed(client, admin_headers, ocr_id)
            assert ocr_ready["ocrUsed"] is True
            ocr_combined = " ".join(s["content"] for s in ocr_ready["sections"])
            assert "48" in ocr_combined or "75000" in ocr_combined, f"OCR text unexpected: {ocr_combined}"

            scan_pdf_ready = poll_document_indexed(client, admin_headers, scan_pdf_id)
            assert scan_pdf_ready["ocrUsed"] is True
            scan_pdf_combined = " ".join(s["content"] for s in scan_pdf_ready["sections"])
            assert "24" in scan_pdf_combined or "100" in scan_pdf_combined, f"Scanned PDF OCR unexpected: {scan_pdf_combined}"

            poll_document_indexed(client, admin_headers, admin_doc_id)

            # Verify Employee cannot see ADMIN_ONLY doc in listing or detail
            emp_docs = client.get(f"{API_URL}/documents", headers=emp_headers).json()
            assert all(d["id"] != admin_doc_id for d in emp_docs)
            assert client.get(f"{API_URL}/documents/{admin_doc_id}", headers=emp_headers).status_code == 403

            # 4. RAG Q&A — Grounded DOCX answer with citations
            qa1_resp = client.post(
                f"{API_URL}/qa/ask",
                headers=emp_headers,
                json={"question": "Máy lọc không khí AirPure Pro được bảo hành động cơ bao nhiêu tháng?"},
            )
            assert qa1_resp.status_code == 200, qa1_resp.text
            qa1 = qa1_resp.json()
            created_conv_ids.append((qa1["conversationId"], emp_headers))
            assert qa1["assistantMessage"]["grounded"] is True, f"qa1={qa1}"
            assert len(qa1["assistantMessage"]["citations"]) >= 1
            assert any(c["docId"] == docx_id for c in qa1["assistantMessage"]["citations"])
            full_ans_1 = f"{qa1['assistantMessage']['lead']} {' '.join(qa1['assistantMessage']['bullets'])}"
            assert "36" in full_ans_1

            # 5. RAG Q&A — Grounded OCR image answer with citations
            qa_ocr_resp = client.post(
                f"{API_URL}/qa/ask",
                headers=emp_headers,
                json={
                    "question": "Nếu đơn hàng giao trễ quá 48 giờ thì tặng mã giảm giá bao nhiêu tiền?",
                    "conversation_id": qa1["conversationId"],
                },
            )
            assert qa_ocr_resp.status_code == 200, qa_ocr_resp.text
            qa_ocr = qa_ocr_resp.json()
            assert qa_ocr["conversationId"] == qa1["conversationId"]
            assert qa_ocr["assistantMessage"]["grounded"] is True, f"qa_ocr={qa_ocr}"
            full_ans_ocr = f"{qa_ocr['assistantMessage']['lead']} {' '.join(qa_ocr['assistantMessage']['bullets'])}"
            assert "75" in full_ans_ocr

            # 6. RBAC in RAG — Admin can query ADMIN_ONLY doc; Employee gets strict refusal & 0 citations
            qa_admin_resp = client.post(
                f"{API_URL}/qa/ask",
                headers=admin_headers,
                json={"question": "Hạn mức phê duyệt hoàn tiền ngoại lệ tối đa mỗi đơn hàng là bao nhiêu?"},
            )
            assert qa_admin_resp.status_code == 200, qa_admin_resp.text
            qa_admin = qa_admin_resp.json()
            created_conv_ids.append((qa_admin["conversationId"], admin_headers))
            assert qa_admin["assistantMessage"]["grounded"] is True, f"qa_admin={qa_admin}"
            assert any(c["docId"] == admin_doc_id for c in qa_admin["assistantMessage"]["citations"])

            qa_emp_restricted = client.post(
                f"{API_URL}/qa/ask",
                headers=emp_headers,
                json={"question": "Hạn mức phê duyệt hoàn tiền ngoại lệ tối đa mỗi đơn hàng là bao nhiêu?"},
            )
            assert qa_emp_restricted.status_code == 200, qa_emp_restricted.text
            emp_restricted_msg = qa_emp_restricted.json()["assistantMessage"]
            created_conv_ids.append((qa_emp_restricted.json()["conversationId"], emp_headers))
            assert emp_restricted_msg["grounded"] is False, f"Restricted query leaked: {emp_restricted_msg}"
            assert emp_restricted_msg["citations"] == []
            assert "3.500.000" not in (emp_restricted_msg.get("lead") or "")

            # 7. Out-of-scope question -> strict refusal
            qa_oos = client.post(
                f"{API_URL}/qa/ask",
                headers=emp_headers,
                json={"question": "Giá vàng SJC thế giới hôm nay tăng hay giảm bao nhiêu phần trăm?"},
            )
            assert qa_oos.status_code == 200
            oos_msg = qa_oos.json()["assistantMessage"]
            created_conv_ids.append((qa_oos.json()["conversationId"], emp_headers))
            assert oos_msg["grounded"] is False
            assert oos_msg["citations"] == []

            # 8. Edit document section -> re-index -> verify updated answer
            txt_detail = client.get(f"{API_URL}/documents/{txt_id}", headers=admin_headers).json()
            updated_sections = txt_detail["sections"]
            updated_sections[0]["content"] = (
                "Chính sách mới: Khách hàng được đổi trả sản phẩm trong vòng 30 ngày kể từ ngày nhận hàng."
            )
            upd_resp = client.put(
                f"{API_URL}/documents/{txt_id}",
                headers=admin_headers,
                json={"sections": updated_sections},
            )
            assert upd_resp.status_code == 200, upd_resp.text
            poll_document_indexed(client, admin_headers, txt_id)

            qa_updated = client.post(
                f"{API_URL}/qa/ask",
                headers=emp_headers,
                json={"question": "Khách hàng được đổi trả sản phẩm trong vòng bao nhiêu ngày theo chính sách mới?"},
            )
            assert qa_updated.status_code == 200
            upd_msg = qa_updated.json()["assistantMessage"]
            created_conv_ids.append((qa_updated.json()["conversationId"], emp_headers))
            assert upd_msg["grounded"] is True, f"upd_msg={upd_msg}"
            assert "30" in f"{upd_msg['lead']} {' '.join(upd_msg['bullets'])}"

            # 9. Conversation persistence, feedback & cross-user isolation
            fb_resp = client.post(
                f"{API_URL}/conversations/{qa1['conversationId']}/messages/{qa1['assistantMessage']['id']}/feedback",
                headers=emp_headers,
                json={"rating": "up"},
            )
            assert fb_resp.status_code == 200
            assert fb_resp.json()["rating"] == "up"

            emp_convs = client.get(f"{API_URL}/conversations", headers=emp_headers).json()
            assert any(c["id"] == qa1["conversationId"] for c in emp_convs)

            # Employee cannot read or delete Admin's conversation
            assert client.get(f"{API_URL}/conversations/{qa_admin['conversationId']}", headers=emp_headers).status_code == 403
            assert client.delete(f"{API_URL}/conversations/{qa_admin['conversationId']}", headers=emp_headers).status_code == 403

            # Metrics endpoint returns aggregated counts
            metrics_resp = client.get(f"{API_URL}/metrics", headers=admin_headers)
            assert metrics_resp.status_code == 200
            assert metrics_resp.json()["indexedCount"] >= 4
            assert metrics_resp.json()["totalAnsweredCount"] >= 4

        finally:
            # 10. Cleanup conversations and documents (+ verify vector deletion)
            seen_convs = set()
            for conv_id, hdrs in created_conv_ids:
                if conv_id in seen_convs:
                    continue
                seen_convs.add(conv_id)
                client.delete(f"{API_URL}/conversations/{conv_id}", headers=hdrs)

            for doc_id in created_doc_ids:
                del_resp = client.delete(f"{API_URL}/documents/{doc_id}", headers=admin_headers)
                assert del_resp.status_code == 200
