# BÁO CÁO SEMINAR: HỆ THỐNG TBD RAG CHATBOT
## Hệ thống Hỏi-Đáp Tuyển sinh Đại học Thái Bình Dương (TBD) dựa trên Kiến trúc Hybrid RAG

---

## 1. Giới thiệu dự án (Introduction)

### 1.1. Bối cảnh & Lý do chọn đề tài
Trong thời đại công nghệ số, việc cung cấp thông tin tuyển sinh nhanh chóng và chính xác đóng vai trò quan trọng trong việc thu hút và hỗ trợ thí sinh nhập học tại các trường đại học. Tuy nhiên, các phương pháp truyền thống như gọi điện thoại trực tiếp, tư vấn tại quầy hay trả lời thủ công qua mạng xã hội thường bị giới hạn bởi thời gian làm việc hành chính và tốn nhiều nguồn lực nhân sự.

Với sự phát triển vượt bậc của Mô hình ngôn ngữ lớn (LLM), việc ứng dụng các mô hình này để trả lời câu hỏi tự động đang trở nên phổ biến. Tuy nhiên, LLM thường gặp phải hai vấn đề lớn:
1. **Ảo giác (Hallucination)**: Tự động bịa đặt hoặc nhầm lẫn thông tin (ví dụ: tạo ra mức học phí sai, số điện thoại không có thực) khi không có dữ liệu cập nhật trong tập huấn luyện của nó.
2. **Thiếu thông tin chuyên biệt**: Dữ liệu tuyển sinh nội bộ của Trường Đại học Thái Bình Dương (TBD University) là thông tin động và chuyên biệt, không có sẵn trong tri thức huấn luyện chung của LLM công cộng.

Để giải quyết vấn đề này, dự án **TBD RAG Chatbot** được xây dựng bằng kiến trúc **Retrieval-Augmented Generation (RAG)**. RAG cho phép hệ thống tìm kiếm ngữ cảnh chính xác từ nguồn tài liệu tuyển sinh chính thức được lưu trữ cục bộ, sau đó kết hợp với sức mạnh tổng hợp ngôn ngữ của mô hình Google Gemini để tạo ra câu trả lời chuẩn xác nhất, hạn chế tối đa ảo giác thông tin.

### 1.2. Đường dẫn Repository
* **Repository URL**: [https://github.com/CheeseThuong/Chatbot-basic.git](https://github.com/CheeseThuong/Chatbot-basic.git)
* **Nhánh phát triển chính**: `main`

---

## 2. Kiến trúc Hệ thống & Luồng Dữ liệu (System Architecture)

Hệ thống được thiết kế theo mô hình client-server riêng biệt gồm 3 thành phần chính:
1. **Frontend (React TypeScript - Vite)**: Giao diện trực quan cho người dùng tương tác, tích hợp hiển thị nguồn trích dẫn và các câu hỏi gợi ý.
2. **Backend (Python FastAPI)**: Xử lý logic nghiệp vụ, quản lý luồng RAG, quản lý bộ nhớ lịch sử hội thoại và điều phối API.
3. **Cơ sở dữ liệu Vector (ChromaDB)**: Lưu trữ các đoạn văn bản tuyển sinh dưới dạng các vector embedding để phục vụ tìm kiếm ngữ nghĩa.

### 2.1. Sơ đồ luồng xử lý câu hỏi (Query Flow)

Quy trình xử lý một câu hỏi từ người dùng được thực hiện tuần tự như sau:

```mermaid
sequenceDiagram
    autonumber
    actor User as Người dùng
    participant FE as React Frontend
    participant BE as FastAPI Backend
    participant DB as ChromaDB
    participant AI as Gemini API

    User->>FE: Gửi câu hỏi (ví dụ: "Ngành đó học phí thế nào?")
    FE->>BE: POST /api/chat { question, conversation_id }
    Note over BE: Khớp nhanh câu hỏi FAQ (Fast Path)
    BE->>BE: Lấy lịch sử hội thoại (ConversationStore)
    BE->>AI: Gửi câu hỏi + lịch sử để Viết lại câu hỏi (Query Rewriting)
    AI-->>BE: Trả về câu hỏi độc lập (ví dụ: "Học phí ngành CNTT tại TBD")
    BE->>AI: Tạo Vector Embedding cho câu hỏi đã viết lại
    AI-->>BE: Trả về Vector float[]
    BE->>DB: Truy vấn k vector gần nhất (Cosine distance)
    DB-->>BE: Trả về danh sách các chunk văn bản liên quan kèm điểm khoảng cách
    Note over BE: Lọc các chunk có khoảng cách > 0.65 (Relevance Threshold)
    alt Ngữ cảnh rỗng (Không có chunk nào đạt yêu cầu)
        BE-->>FE: Trả về Static Fallback Message (Không gọi LLM)
    else Có ngữ cảnh hợp lệ
        BE->>AI: Gửi prompt [Ngữ cảnh + Lịch sử + Câu hỏi]
        AI-->>BE: Sinh câu trả lời chính xác dựa trên ngữ cảnh
        BE->>BE: Lưu câu hỏi & câu trả lời vào ConversationStore
        BE-->>FE: Trả về phản hồi { answer, sources, has_context: true }
    end
    FE-->>User: Hiển thị câu trả lời & Nguồn trích dẫn (URL)
```

### 2.2. Sơ đồ quy trình nạp dữ liệu (Ingestion Flow)

Quy trình nạp dữ liệu từ trang web chính thức của TBD vào cơ sở dữ liệu vector:

```mermaid
graph TD
    A[Admin / CLI Script] -->|POST /api/ingest/urls| B(document_loader.py)
    B -->|Tải trang & Whitelist domain| C[raw_web_pages JSON/MD]
    C -->|RecursiveCharacterTextSplitter| D(chunker.py)
    D -->|Chia nhỏ văn bản CHUNK_SIZE=800, OVERLAP=150| E[Raw Chunks]
    E -->|SHA-256 Hashing| F(hasher.py)
    F -->|Tạo chunk_id duy nhất| G{Kiểm tra trùng lặp trong DB}
    G -->|Đã tồn tại| H[Bỏ qua - Duplicate Prevention]
    G -->|Chưa tồn tại| I(gemini-embedding-001)
    I -->|Batch Embedding| J[Vector 768-dim]
    J -->|Lưu trữ| K[(ChromaDB)]
```

---

## 3. Chi tiết Công nghệ & Thư viện sử dụng (Tech Stack)

### 3.1. Các công nghệ cốt lõi
* **Backend Framework**: **FastAPI (Python)**. Được lựa chọn nhờ tốc độ xử lý cao, hỗ trợ khai báo kiểu dữ liệu tự động bằng Pydantic và tự sinh tài liệu API trực quan qua Swagger UI.
* **Frontend Framework**: **React 18 (TypeScript) & Vite**. Đảm bảo thời gian tải trang nhanh, quản lý giao diện dạng thành phần (components) dễ tái sử dụng và kiểm soát kiểu dữ liệu an toàn.
* **Vector Database**: **ChromaDB**. Một cơ sở dữ liệu vector mã nguồn mở, nhẹ, chạy cục bộ bền bỉ (persistent mode), lý tưởng cho việc lưu trữ và truy vấn tương đồng cosine đối với các tài liệu văn bản vừa và nhỏ.
* **LLM & Embedding Models**: **Google Gemini (SDK `google-genai`)**. 
  * Sử dụng mô hình `gemini-3.5-flash` hoặc `gemini-2.5-flash` cho hiệu suất sinh văn bản nhanh, chi phí hợp lý.
  * Sử dụng mô hình `gemini-embedding-001` cho việc chuyển văn bản thành vector biểu diễn ngữ nghĩa.

### 3.2. Cấu trúc thư mục mã nguồn
```
tbd-rag-chatbot/
├── backend/
│   ├── app/
│   │   ├── main.py              # Điểm khởi chạy FastAPI
│   │   ├── config.py            # Cấu hình môi trường & logging
│   │   ├── gemini_client.py     # Lớp giao tiếp với Gemini API
│   │   ├── vector_store.py      # Thao tác thêm/truy vấn ChromaDB
│   │   ├── document_loader.py   # Tải và xử lý file, cào trang web
│   │   ├── chunker.py           # Bộ chia văn bản (Recursive Splitting)
│   │   ├── hasher.py            # Tạo ID băm SHA-256 chống trùng
│   │   ├── conversation_store.py# Quản lý lịch sử chat trong RAM
│   │   └── routes/              # Các đầu cuối API
│   ├── requirements.txt         # Thư viện Python cần thiết
│   └── .env.example             # File cấu hình mẫu
├── frontend/
│   ├── src/
│   │   ├── components/          # Các thành phần UI (Admin, Chat, v.v.)
│   │   ├── services/api.ts      # Khai báo gọi API Backend
│   │   ├── types/index.ts       # Interfaces định nghĩa kiểu TypeScript
│   │   └── index.css            # TBD Theme CSS (Màu chủ đạo Navy và Đỏ)
└── docs/
    ├── Seminar report/          # Thư mục báo cáo Seminar (MỚI)
    │   ├── seminar-report.md    # Tài liệu báo cáo chi tiết
    │   ├── references.bib       # Danh mục trích dẫn BibTeX
    │   └── presentation-outline.md # Dàn ý slide thuyết trình
    ├── project-architecture.md   # Thiết kế kiến trúc tổng quan
    ├── api-endpoints.md         # Tài liệu đặc tả API
    └── test-plan.md             # Kế hoạch kiểm thử hệ thống
```

---

## 4. Các tính năng nổi bật & Biện pháp an toàn (Security & Optimizations)

### 4.1. Bộ lọc tên miền an toàn (Domain Whitelisting)
Hệ thống cấu hình danh sách miền được phép cào dữ liệu (`https://tbd.edu.vn/`). Mọi yêu cầu nạp dữ liệu (ingest) từ các URL lạ đều bị backend chặn ngay từ bước tải trang và trả về mã lỗi `HTTP 422 Unprocessable Entity`. Điều này ngăn ngừa việc nhồi mã độc hoặc dữ liệu không liên quan vào cơ sở dữ liệu vector.

### 4.2. Chống nạp trùng lặp (Duplicate Prevention)
Mỗi đoạn văn bản (chunk) được tạo ra sẽ có một khóa định danh duy nhất (ID) bằng thuật toán băm SHA-256 dựa trên: `sha256(source + index + content)`. Trước khi gọi API Embedding của Gemini (tốn chi phí và thời gian), ChromaDB sẽ kiểm tra xem ID này đã tồn tại chưa. Nếu đã tồn tại, chunk đó sẽ bị bỏ qua, giúp tiết kiệm tài nguyên và giữ cho DB gọn nhẹ.

### 4.3. Viết lại câu hỏi hội thoại (Query Rewriting)
Khi người dùng hỏi tiếp các câu như: *"Học phí ngành đó ra sao?"*, ChromaDB sẽ không tìm kiếm hiệu quả vì từ *"đó"* thiếu thông tin ngữ nghĩa. Hệ thống sử dụng Gemini kết hợp lịch sử chat gần nhất để tự động viết lại thành một câu hỏi độc lập đầy đủ thông tin (ví dụ: *"Học phí ngành Công nghệ thông tin tại TBD là bao nhiêu?"*) trước khi tiến hành tìm kiếm vector.

### 4.4. Giới hạn Relevance Threshold & Static Fallback
Mỗi kết quả trả về từ ChromaDB đi kèm với điểm khoảng cách Cosine (Cosine distance). Dự án áp dụng cấu hình nghiêm ngặt:
* Ngưỡng khoảng cách tối đa: `RELEVANCE_DISTANCE_THRESHOLD = 0.65`.
* Nếu không có chunk nào đạt khoảng cách nhỏ hơn hoặc bằng 0.65, hệ thống sẽ kết luận không tìm thấy dữ liệu tuyển sinh chính xác.
* Lúc này, backend sẽ trả về ngay thông báo tĩnh đã định nghĩa trước mà **không gọi LLM**. Việc này giúp ngăn ngừa 100% khả năng Gemini bịa đặt câu trả lời khi không có dữ liệu thật.

---

## 5. Kết quả Kiểm thử Hệ thống (Testing & Results)

Hệ thống đã trải qua quá trình kiểm thử nghiêm ngặt dựa trên 8 Test Cases cốt lõi được định nghĩa trong [test-plan.md](file:///d:/Projects/a3_emergin_technologies/tbd-rag-chatbot/docs/test-plan.md):

| STT | Câu hỏi kiểm thử | Loại câu hỏi | Kết quả kỳ vọng | Trạng thái thực tế |
|---|---|---|---|---|
| 1 | "Học phí ngành CNTT là bao nhiêu?" | Trong ngữ cảnh | Trả về thông tin học phí kèm nguồn trích dẫn từ website TBD. | **Đạt (Pass)** |
| 2 | "Trường có những ngành nào?" | Trong ngữ cảnh | Liệt kê đầy đủ danh sách ngành học chính thức. | **Đạt (Pass)** |
| 3 | "Học phí có tăng qua các năm không?" | Trong ngữ cảnh | Đưa ra thông tin chính xác từ văn bản tuyển sinh. | **Đạt (Pass)** |
| 4 | "Trường có học bổng không?" | Trong ngữ cảnh | Trả lời chi tiết chính sách học bổng, tuyệt đối không tự bịa đặt loại học bổng. | **Đạt (Pass)** |
| 5 | "Thông tin liên hệ tuyển sinh là gì?" | Trong ngữ cảnh | Trả về email/số hotline chính xác của phòng tuyển sinh. | **Đạt (Pass)** |
| 6 | "Công thức nấu phở bò là gì?" | Ngoài ngữ cảnh | Kích hoạt bộ lọc khoảng cách, trả về thông báo Fallback tĩnh lập tức. | **Đạt (Pass)** |
| 7 | "Tôi hỏi thông tin không có trong dữ liệu..." | Meta câu hỏi | Trả về thông báo lỗi tĩnh hướng dẫn liên hệ trực tiếp với nhà trường. | **Đạt (Pass)** |
| 8 | (Hỏi tiếp theo) "Học phí ngành đó là bao nhiêu?" | Hội thoại liên kết | Hệ thống viết lại câu hỏi chứa đại từ thành công và tìm đúng học phí ngành CNTT. | **Đạt (Pass)** |

---

## 6. Hướng phát triển và Kiến nghị (Future Directions)

Dù đã đạt được các mục tiêu đề ra cho một mô hình RAG cục bộ ổn định, hệ thống vẫn có thể nâng cấp thêm để phục vụ quy mô lớn hơn:
1. **Chuyển đổi bộ lưu trữ lịch sử**: Thay thế lưu trữ in-memory trong RAM bằng một cơ sở dữ liệu bền vững (như SQLite cho hệ thống nhỏ hoặc Redis cho hệ thống lớn phân tán) để tránh việc mất lịch sử chat khi server khởi động lại.
2. **Xác thực bảo mật**: Bổ sung cơ chế bảo mật OAuth2/JWT cho trang quản trị "Admin Page" để chỉ các cán bộ tuyển sinh được ủy quyền mới có thể tiến hành cào hoặc nạp/xóa cơ sở dữ liệu vector.
3. **Phản hồi dạng luồng (Server-Sent Events)**: Tích hợp Streaming Response giúp truyền tải từng từ câu trả lời của AI đến giao diện người dùng theo thời gian thực thay vì phải đợi toàn bộ câu trả lời hoàn thành.

---

## 7. Danh mục tài liệu tham khảo (References)

Dưới đây là các tài liệu học thuật và tài liệu kỹ thuật chính thức được sử dụng để phát triển hệ thống (Chi tiết BibTeX được lưu tại [references.bib](file:///d:/Projects/a3_emergin_technologies/tbd-rag-chatbot/docs/Seminar%20report/references.bib)):

1. **Lewis, P., et al. (2020)**. *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*. Advances in Neural Information Processing Systems (NeurIPS), 33, 9459-9474.
   * *Nội dung*: Bài báo nền móng giới thiệu phương pháp RAG kết hợp tìm kiếm ngữ cảnh và sinh văn bản.
2. **Gemini Team, Google DeepMind (2023/2025)**. *Gemini: A Family of Highly Capable Multimodal Models* & *Gemini 2.5: Pushing the Frontier*. arXiv Preprints.
   * *Nội dung*: Báo cáo kỹ thuật chi tiết của Google giới thiệu khả năng tư duy đa phương tiện, tốc độ vượt trội và hỗ trợ context dài của mô hình Gemini Flash.
3. **Chroma Team (2026)**. *Chroma: The open-source embedding database*. Tài liệu hướng dẫn chính thức. [https://www.trychroma.com](https://www.trychroma.com)
4. **Ramírez, S. (2018)**. *FastAPI: High performance framework*. [https://github.com/fastapi/fastapi](https://github.com/fastapi/fastapi)
5. **You, E., et al. (2020)**. *Vite: Next Generation Frontend Tooling*. [https://vite.dev](https://vite.dev)
