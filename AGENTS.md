# AGENTS.md — KnowDesk AI

> Tài liệu hướng dẫn dành cho AI coding agent khi làm việc trong repository KnowDesk AI.  
> Đọc toàn bộ tài liệu này trước khi phân tích, tạo, sửa, xóa hoặc di chuyển mã nguồn.

## 1. Tổng quan dự án

**Tên dự án:** KnowDesk AI  
**Mục tiêu:** Xây dựng hệ thống hỏi đáp tri thức nội bộ doanh nghiệp sử dụng Retrieval-Augmented Generation (RAG) và Large Language Model (LLM).

Hệ thống cho phép:
- Quản trị viên quản lý tài khoản, vai trò và quyền truy cập.
- Người quản lý tri thức tải lên, phân loại và quản lý tài liệu nội bộ.
- Hệ thống trích xuất nội dung từ PDF, DOCX, TXT và OCR tài liệu scan khi cần.
- Nội dung tài liệu được làm sạch, chia thành các đoạn nhỏ (chunks), tạo embedding và lập chỉ mục để tìm kiếm.
- Nhân viên đặt câu hỏi bằng ngôn ngữ tự nhiên và nhận câu trả lời dựa trên tài liệu được phép truy cập, kèm nguồn trích dẫn.
- Người dùng quản lý lịch sử hội thoại và đánh giá câu trả lời.

Đây là **đồ án môn học**, không phải hệ thống production. Ưu tiên thiết kế dễ hiểu, chạy được, có thể trình bày và chứng minh được các quyết định kiến trúc. Không tự ý mở rộng thành một nền tảng doanh nghiệp phức tạp.

## 2. Nguyên tắc làm việc của agent

1. **Khảo sát trước khi sửa:** Ưu tiên sử dụng Graphify để xác định cấu trúc và phạm vi ảnh hưởng. Chỉ đọc mã nguồn, README, cấu hình và tài liệu liên quan trực tiếp đến nhiệm vụ. Luôn kiểm tra trạng thái Git và đối chiếu mã nguồn thực tế trước khi thay đổi.
2. **Tôn trọng hiện trạng:** không giả định cấu trúc trong tài liệu này đã được triển khai đầy đủ. Cấu trúc và công nghệ đang có trong repository là nguồn tham chiếu thực tế.
3. **Không tự ý viết lại:** không thay framework, database, thư viện cốt lõi, cách tổ chức service hoặc API đã thống nhất nếu chưa có yêu cầu rõ ràng.
4. **Ưu tiên thay đổi nhỏ:** chỉ sửa những phần cần thiết để hoàn thành yêu cầu; tránh refactor diện rộng không được yêu cầu.
5. **Không tạo code giả vờ hoạt động:** không để TODO, mock hoặc dữ liệu hard-code được trình bày như chức năng đã hoàn chỉnh. Nếu dùng mock cho demo hoặc phát triển song song, phải ghi rõ.
6. **Không bịa kết quả kiểm thử:** chỉ báo đã chạy test khi thực sự chạy và có kết quả. Nêu rõ test nào chưa chạy hoặc bị chặn.
7. **Giải thích các quyết định quan trọng:** khi thêm service, thư viện, bảng dữ liệu, endpoint hoặc luồng giao tiếp mới, cần nêu lý do và ảnh hưởng.
8. **Không tự ý thay đổi dữ liệu người dùng:** không xóa database, volume, file tải lên, migration hoặc dữ liệu demo nếu chưa được yêu cầu.
9. **Bảo mật thông tin:** không ghi API key, mật khẩu, token, secret hoặc thông tin nhạy cảm vào source code, log, commit hay tài liệu mẫu.
10. **Không over-engineer:** chỉ dùng pattern, abstraction, queue hoặc công cụ bổ sung khi có nhu cầu rõ ràng trong phạm vi đồ án.

## 2.1. Graphify và tối ưu tài nguyên AI

Dự án sử dụng Graphify để hỗ trợ phân tích kiến trúc,
quan hệ phụ thuộc và phạm vi ảnh hưởng của mã nguồn.

### Khảo sát trước khi triển khai

- Kiểm tra sự tồn tại của graphify-out/graph.json.
- Với nhiệm vụ liên quan nhiều file hoặc service,
  ưu tiên truy vấn Graphify trước khi đọc diện rộng.
- Sử dụng graphify query, graphify path và graphify explain
  để xác định các thành phần liên quan.
- Ưu tiên ngân sách 1000 token cho truy vấn ban đầu.
- Chỉ mở rộng phạm vi khi kết quả chưa đủ thông tin.
- Không đọc toàn bộ graph.json hoặc GRAPH_REPORT.md
  cho những nhiệm vụ nhỏ.
- Luôn đối chiếu kết quả với mã nguồn thực tế trước khi sửa.
- Nếu graph không tồn tại hoặc đã lỗi thời,
  tiếp tục khảo sát trực tiếp các file liên quan.

### Tiết kiệm quota

- Không tự động chạy lại toàn bộ Graphify mỗi phiên.
- Không tự động sử dụng nhiều subagent cho nhiệm vụ đơn giản.
- Không đọc lại file đã phân tích nếu chưa thay đổi.
- Không refactor ngoài phạm vi yêu cầu.
- Ưu tiên chạy test liên quan trước, mở rộng kiểm thử
  khi thay đổi có ảnh hưởng liên service.
- Không tạo báo cáo dài hoặc tài liệu dư thừa.
- Với nhiệm vụ lớn, duy trì checklist tiến độ ngắn
  để có thể tiếp tục ở phiên sau.

### Quản lý knowledge graph

- Ưu tiên cập nhật graph theo phần thay đổi khi cần.
- Không tự động chạy semantic extraction tốn tài nguyên
  nếu người dùng chưa yêu cầu.
- Không đưa .env, credentials, backup, dữ liệu cá nhân,
  tài liệu nội bộ và dữ liệu production vào Graphify.
- Phân biệt Graphify phục vụ phân tích mã nguồn với
  hệ thống RAG phục vụ người dùng KnowDesk AI.

## 3. Kiến trúc định hướng

Dự án định hướng theo **Monorepo + Microservices**. Mỗi service có trách nhiệm nghiệp vụ riêng và giao tiếp thông qua API hoặc message broker. Không chia service chỉ để tăng số lượng thành phần.

### 3.1. Các thành phần dự kiến

| Thành phần | Trách nhiệm chính |
|---|---|
| Frontend | Giao diện đăng nhập, quản trị, quản lý tài liệu và chat AI |
| API Gateway | Cổng tiếp nhận request từ frontend và định tuyến tới backend service |
| Identity Service | Đăng nhập, xác thực, người dùng, vai trò, quyền và phòng ban |
| Document Service | Upload, metadata, phân loại, cập nhật, xóa và trạng thái tài liệu |
| Processing Service | Điều phối trích xuất, làm sạch, phân tích cấu trúc và chunking |
| OCR Service | Nhận dạng nội dung từ PDF scan hoặc hình ảnh khi cần |
| Embedding Service | Tạo vector từ chunks hoặc câu hỏi |
| Retrieval Service | Lập chỉ mục, tìm kiếm vector và lọc tài liệu theo quyền |
| AI/QA Service | Điều phối pipeline RAG, xây dựng context/prompt và trả câu trả lời có căn cứ |
| LLM Service | Cung cấp khả năng sinh câu trả lời; định hướng dùng Ollama và mô hình Qwen nội bộ |
| Conversation Service | Lưu và truy xuất hội thoại, tin nhắn và đánh giá câu trả lời |

Các service trên là ranh giới nghiệp vụ định hướng. Nếu repository hiện tại có cách chia khác đã được nhóm thống nhất, không tự ý đổi cấu trúc; hãy đề xuất thay đổi trước.

### 3.2. Công nghệ định hướng

- Frontend: React + Vite.
- Backend: Python + FastAPI.
- Dữ liệu nghiệp vụ: PostgreSQL.
- Vector database: Qdrant.
- Message broker: RabbitMQ.
- File/object storage: MinIO.
- LLM runtime: Ollama, dự kiến mô hình Qwen.
- Đóng gói môi trường: Docker Compose.

Đây là định hướng đã thảo luận, không phải lý do để agent tự cài đặt hoặc nâng cấp toàn bộ stack. Luôn kiểm tra `package.json`, `requirements.txt`, Dockerfile, compose file và lockfile hiện có trước.

## 4. Ranh giới và nguyên tắc giữa các service

- Mỗi service chỉ sở hữu nghiệp vụ và dữ liệu thuộc phạm vi của nó.
- Service khác không được truy cập trực tiếp database/schema nội bộ của service sở hữu dữ liệu; phải dùng API hoặc event đã thống nhất.
- Frontend gọi backend thông qua API Gateway theo cấu hình thực tế của dự án; không tự ý gọi trực tiếp từng service nếu kiến trúc hiện tại yêu cầu đi qua Gateway.
- Giao tiếp đồng bộ dùng REST API khi cần phản hồi ngay.
- Giao tiếp bất đồng bộ qua RabbitMQ phù hợp với tác vụ xử lý tài liệu kéo dài. Không dùng message broker cho mọi thao tác nhỏ.
- Chỉ thêm event khi có consumer, mục đích và quy tắc xử lý lỗi rõ ràng.
- Không để một service import trực tiếp module nội bộ của service khác. Có thể chia sẻ hợp đồng API/schema ở mức cần thiết, nhưng tránh tạo thư viện dùng chung khiến các service phụ thuộc chặt vào nhau.
- Không bắt buộc phải có một database server riêng cho từng service trong đồ án. Có thể dùng chung PostgreSQL server nhưng cần phân định quyền sở hữu dữ liệu rõ ràng.

## 5. Luồng nghiệp vụ cốt lõi

### 5.1. Upload và xử lý tài liệu

Luồng định hướng:
1. Knowledge Manager chọn và tải tài liệu lên qua giao diện.
2. Request đi qua API Gateway đến Document Service.
3. Document Service kiểm tra loại file, kích thước và thông tin cơ bản; tạo metadata và lưu file gốc vào storage.
4. Document Service ghi nhận trạng thái ban đầu, ví dụ `PENDING`.
5. Document Service phát event để Processing Service bắt đầu xử lý bất đồng bộ (nếu RabbitMQ được triển khai trong cấu hình hiện tại).
6. Processing Service xác định loại tài liệu và trích xuất văn bản. PDF/DOCX có text layer thì ưu tiên parser thông thường.
7. Chỉ gọi OCR Service nếu trang tài liệu là scan hoặc hình ảnh không có lớp văn bản phù hợp.
8. Làm sạch văn bản nhưng phải giữ thông tin nguồn cần thiết như tên tài liệu, trang, tiêu đề hoặc vị trí đoạn.
9. Chia văn bản thành chunks có kích thước hợp lý; tránh cắt mất ngữ nghĩa hoặc tách rời tiêu đề khỏi nội dung liên quan.
10. Gọi Embedding Service để tạo vector cho chunks.
11. Gọi Retrieval Service để lưu vector và metadata vào Qdrant.
12. Cập nhật trạng thái tài liệu thành `INDEXED`; nếu thất bại thì ghi trạng thái `FAILED` cùng thông tin lỗi có thể xử lý.
13. Giao diện hiển thị trạng thái xử lý cho Knowledge Manager.

Yêu cầu quan trọng:
- OCR là bước có điều kiện, không phải bước bắt buộc với mọi file.
- Phải giữ liên kết giữa vector/chunk và tài liệu nguồn để tạo citations.
- Xử lý thất bại không được khiến trạng thái tài liệu hiển thị thành thành công.
- Tác vụ có thể retry cần tránh tạo dữ liệu trùng lặp ngoài ý muốn.

### 5.2. Hỏi đáp bằng RAG

Luồng định hướng:
1. Employee gửi câu hỏi từ giao diện chat.
2. API Gateway xác thực request và chuyển đến AI/QA Service.
3. AI/QA Service lấy thông tin người dùng và phạm vi quyền truy cập từ cơ chế xác thực đã thống nhất.
4. Gọi Embedding Service để vector hóa câu hỏi.
5. Gọi Retrieval Service để tìm các chunks liên quan trong Qdrant.
6. Retrieval Service áp dụng bộ lọc quyền truy cập trước hoặc trong quá trình truy xuất; không được trả về tài liệu người dùng không có quyền xem.
7. AI/QA Service tạo context từ các chunks phù hợp, giữ thông tin nguồn và vị trí trích dẫn.
8. Gọi LLM Service để sinh câu trả lời dựa trên context.
9. Nếu không có bằng chứng phù hợp, hệ thống cần nói rõ không tìm thấy thông tin đủ căn cứ thay vì tự suy đoán.
10. Lưu câu hỏi, câu trả lời và dữ liệu trích dẫn qua Conversation Service.
11. Trả câu trả lời và nguồn trích dẫn về giao diện.

Yêu cầu quan trọng:
- Câu trả lời cần dựa trên tài liệu được truy xuất, không được tự tạo nguồn.
- Citation phải có định danh tài liệu và thông tin vị trí nếu dữ liệu nguồn có hỗ trợ (ví dụ: số trang hoặc tiêu đề mục).
- Không bỏ qua kiểm tra quyền chỉ vì câu hỏi được gửi từ AI/QA Service.
- Không đưa bí mật, prompt nội bộ hoặc thông tin người dùng khác vào context không cần thiết.

### 5.3. Hội thoại

- Conversation Service quản lý hội thoại và tin nhắn.
- Cần phân biệt hội thoại thuộc về người dùng nào.
- Người dùng chỉ được xem, tiếp tục hoặc xóa hội thoại của chính mình, trừ quyền quản trị được nhóm đặc tả rõ.
- Đánh giá câu trả lời phải gắn với câu trả lời/hội thoại tương ứng.

## 6. Quy ước cấu trúc code

Ưu tiên cấu trúc đơn giản, nhất quán. Không tạo thư mục rỗng hoặc abstraction không có nhu cầu.

### 6.1. Backend FastAPI tham chiếu

```text
<service-name>/
├── app/
│   ├── main.py
│   ├── api/
│   │   ├── routes/
│   │   └── dependencies.py
│   ├── core/
│   │   └── config.py
│   ├── schemas/
│   ├── models/
│   ├── services/
│   ├── repositories/
│   ├── clients/              # nếu service gọi service/hệ thống ngoài
│   └── infrastructure/       # database, broker, storage, model runtime...
├── tests/
├── Dockerfile
├── requirements.txt
└── README.md
```

Không bắt buộc mọi service phải có đủ tất cả thư mục. Chỉ tạo thành phần phù hợp với nghiệp vụ của service.

### 6.2. Frontend React tham chiếu

```text
frontend/
├── src/
│   ├── assets/
│   ├── components/
│   ├── layouts/
│   ├── pages/
│   ├── routes/
│   ├── services/             # API clients
│   ├── hooks/
│   ├── contexts/             # nếu thực sự cần
│   └── utils/
├── public/
├── package.json
└── Dockerfile
```

Tuân thủ ngôn ngữ, cách đặt tên và cấu trúc đã có trong repository. Không tự ý chuyển JavaScript sang TypeScript hoặc ngược lại.

### 6.3. Trách nhiệm của từng lớp backend

- **Route/API:** nhận request, kiểm tra đầu vào ở mức giao tiếp, gọi service và trả response. Không đặt toàn bộ nghiệp vụ trong route.
- **Schema:** định nghĩa request/response và validate dữ liệu.
- **Service:** xử lý nghiệp vụ và điều phối các thành phần.
- **Repository:** truy vấn và ghi dữ liệu thuộc service.
- **Model:** định nghĩa cấu trúc dữ liệu ORM nếu dự án dùng ORM.
- **Client/Infrastructure:** giao tiếp với Qdrant, RabbitMQ, MinIO, Ollama, PostgreSQL hoặc API bên ngoài.

## 7. Quy ước code

### Python / FastAPI
- Dùng tên biến, hàm và module theo `snake_case`; class theo `PascalCase`.
- Ưu tiên type hints cho hàm và dữ liệu quan trọng.
- Dùng Pydantic schema để validate dữ liệu API.
- Dùng `HTTPException` hoặc cơ chế exception thống nhất; không trả lỗi giả dạng HTTP 200.
- Không đặt thông tin cấu hình cố định trong code; đọc từ environment/config.
- Không nuốt exception. Ghi log vừa đủ, không log token hoặc nội dung nhạy cảm.
- Tách logic nghiệp vụ khỏi endpoint và truy vấn database.

### React
- Component và page cần có trách nhiệm rõ ràng.
- Tách API calls khỏi phần trình bày giao diện.
- Hiển thị đầy đủ trạng thái loading, empty, success và error ở các luồng chính.
- Không hard-code URL API ở nhiều vị trí; dùng cấu hình môi trường hoặc lớp API client hiện có.
- Không lưu secret trong biến môi trường có tiền tố public của frontend.
- Giữ giao diện nhất quán với thiết kế hiện tại; không tự ý thiết kế lại toàn bộ khi chỉ được yêu cầu sửa một chức năng.

### API
- Endpoint đặt tên rõ ràng, nhất quán; ưu tiên resource-oriented REST.
- Request/response phải có schema và ví dụ khi API được dùng bởi service khác.
- Thống nhất mã trạng thái HTTP và định dạng lỗi.
- Không tự ý đổi tên endpoint, field hoặc kiểu dữ liệu đã được service khác sử dụng.
- Khi thay đổi API, cập nhật tài liệu API và các nơi gọi liên quan.

### Database và migration
- Mỗi service quản lý schema/bảng thuộc phạm vi của mình.
- Thay đổi schema phải có migration nếu dự án sử dụng migration.
- Không chỉnh sửa migration đã áp dụng ở môi trường dùng chung; tạo migration mới.
- Không xóa dữ liệu hoặc volume trong các lệnh mặc định.
- Thêm index khi có lý do truy vấn rõ ràng; tránh tối ưu hóa sớm.

## 8. Bảo mật và phân quyền

- Mọi endpoint cần xác định rõ có yêu cầu đăng nhập hay không.
- Không tin dữ liệu `user_id`, role hoặc department do client tự gửi nếu chưa được xác thực.
- Kiểm tra quyền ở backend; ẩn nút trên frontend không được xem là cơ chế bảo mật.
- Áp dụng quyền truy cập tài liệu trong cả luồng Retrieval.
- Không commit `.env`, mật khẩu, API key, JWT secret hoặc thông tin kết nối thật.
- Cung cấp `.env.example` với giá trị mẫu không nhạy cảm.
- Không trả stack trace, secret hoặc thông tin nội bộ trong response cho người dùng cuối.

## 9. Kiểm thử và tiêu chí hoàn thành

Trước khi coi một thay đổi là hoàn tất:
1. Kiểm tra format/lint nếu repository đã cấu hình.
2. Chạy unit test liên quan.
3. Chạy integration test nếu thay đổi ảnh hưởng giao tiếp service hoặc database.
4. Kiểm tra thủ công luồng chính nếu chưa có test tự động phù hợp.
5. Kiểm tra log và trạng thái lỗi.
6. Cập nhật README/API documentation nếu cách chạy hoặc hợp đồng API thay đổi.

Các luồng tối thiểu cần có kiểm thử/demo:
- Đăng nhập và phân quyền cơ bản.
- Upload tài liệu có text layer.
- Upload tài liệu scan và OCR có điều kiện.
- Xử lý tài liệu, chunking và lưu vector.
- Hỏi câu hỏi có câu trả lời tìm được nguồn.
- Hỏi câu không có dữ liệu phù hợp và hệ thống từ chối suy đoán.
- Kiểm tra người dùng không có quyền không truy xuất được tài liệu bị hạn chế.
- Xem lại lịch sử hội thoại.

Khi báo cáo kết quả, ghi rõ lệnh đã chạy và kết quả. Nếu không thể chạy test do thiếu dependency, model hoặc dịch vụ hạ tầng, nói rõ nguyên nhân.

## 10. Git và phối hợp nhóm

Thành viên phụ trách chính:

| Thành viên | Phạm vi chính |
|---|---|
| Văn | Frontend Web, giao diện và tích hợp với API Gateway |
| Quốc | API Gateway, Identity Service và hạ tầng dùng chung |
| Huy | Document Service, Processing Service, OCR Service và xử lý tài liệu |
| Phúc | Embedding Service, Retrieval Service và Qdrant |
| Việt Anh | AI/QA Service, LLM Service và Conversation Service |

Đây là phân công quyền sở hữu chính, không phải ranh giới cấm phối hợp. Các thành viên cần hỗ trợ nhau khi tích hợp và review.

Quy tắc Git:
- Mỗi công việc nên có branch riêng, ví dụ `feature/document-upload` hoặc `fix/retrieval-permission`.
- Không commit trực tiếp lên branch chính nếu nhóm đã thống nhất quy trình Pull Request.
- Commit message ngắn gọn, mô tả đúng thay đổi.
- Không đưa file build, cache, virtual environment, model weights hoặc file dữ liệu lớn vào Git nếu không có yêu cầu rõ ràng.
- Không tự ý force-push, xóa branch của người khác hoặc reset dữ liệu chung.
- Trước khi sửa file do thành viên khác sở hữu, kiểm tra trạng thái Git và phạm vi ảnh hưởng; ưu tiên trao đổi qua issue/PR.

## 11. Làm việc với repository và tài liệu

- Đọc `README.md`, file cấu hình và tài liệu trong `docs/` trước khi triển khai.
- Kiểm tra xem endpoint, model, schema hoặc component tương tự đã tồn tại chưa để tránh tạo bản sao.
- Khi thêm service mới, phải bổ sung hướng dẫn chạy, health check và cấu hình cần thiết.
- Khi thêm biến môi trường, cập nhật `.env.example` và tài liệu liên quan.
- Khi thêm thư viện, giải thích mục đích và chỉ thêm dependency thực sự cần thiết.
- Không tự tạo dữ liệu nghiệp vụ, quy tắc phân quyền hoặc chức năng ngoài phạm vi mà không ghi rõ giả định.

## 12. Những việc agent không được tự ý làm

- Không tự ý thay đổi kiến trúc Microservices thành Monolith hoặc ngược lại.
- Không tự ý gộp/tách service hoặc đổi tên service.
- Không tự ý đổi công nghệ cốt lõi đã được nhóm thống nhất.
- Không tự ý xóa database, migration, Docker volume, file người dùng hoặc dữ liệu demo.
- Không tự ý tạo API key, tài khoản dịch vụ hoặc đăng ký dịch vụ trả phí.
- Không tự ý tải mô hình AI có dung lượng lớn nếu chưa được yêu cầu.
- Không tuyên bố hệ thống an toàn, chính xác hoặc production-ready nếu chưa có kiểm thử chứng minh.
- Không thêm Kubernetes, service mesh, distributed tracing hay hệ thống logging phức tạp chỉ để làm kiến trúc trông lớn hơn.
- Không thay đổi giao diện ngoài phạm vi yêu cầu.

## 13. Cách agent nên phản hồi khi nhận nhiệm vụ

Trước khi sửa code:
1. Tóm tắt yêu cầu và xác định service/thư mục bị ảnh hưởng.
2. Kiểm tra code hiện có và các hợp đồng API liên quan.
3. Nêu ngắn gọn kế hoạch thay đổi nếu công việc có nhiều bước.

Trong khi thực hiện:
1. Thay đổi theo từng phần nhỏ.
2. Giữ tương thích với các service khác.
3. Không sửa file ngoài phạm vi nếu không cần thiết.

Sau khi thực hiện:
1. Tóm tắt file/chức năng đã thay đổi.
2. Nêu các lệnh kiểm thử đã chạy và kết quả thực tế.
3. Nêu biến môi trường, migration hoặc bước chạy bổ sung nếu có.
4. Nêu rõ phần chưa hoàn thành hoặc giả định còn tồn tại.

**Nguyên tắc cuối cùng:** Hãy xây dựng một đồ án Microservices có cấu trúc rõ ràng, hiểu được và có thể demo trọn vẹn. Ưu tiên tính đúng đắn của nghiệp vụ, ranh giới service, luồng dữ liệu và khả năng giải thích kiến trúc hơn số lượng công nghệ hoặc độ phức tạp của code.

## 14. Codebase Architecture & Impact Analysis (Graphify)

When `graphify-out/` exists in this repository, always consult the knowledge graph **before** running broad `grep` searches or reading many raw source files:

1. Check `graphify-out/GRAPH_REPORT.md` first to orient on architecture, god nodes, and community boundaries.
2. Use `graphify query "<question>"`, `graphify path "<NodeA>" "<NodeB>"`, and `graphify explain "<Node>"` to trace call flows, cross-service dependencies, and change impact before editing code.
3. Read raw source files only after narrowing down exact `source_file` and `source_location` targets via the graph (or directly when `graphify-out/` is not present).
4. After doc/paper/image changes, refresh semantic coverage with `/graphify --update`; code AST updates run automatically via the installed Git hook on commit.
