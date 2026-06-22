# BÁO CÁO CHI TIẾT DỰ ÁN: TBD RAG CHATBOT
## Hệ thống Hỏi-Đáp Tuyển sinh Trường Đại học Thái Bình Dương (TBD) dựa trên Kiến trúc Local-First Hybrid RAG

---

## 1. Giới thiệu tổng quan (Executive Summary)

### 1.1. Bối cảnh dự án
Công tác tuyển sinh đại học đòi hỏi việc phản hồi thông tin nhanh chóng, chính xác và nhất quán. Tuy nhiên, việc hỗ trợ thủ công thường gặp khó khăn về thời gian (ngoài giờ hành chính) và tính nhất quán trong các câu trả lời phức tạp về học phí, học bổng hay quy trình xét tuyển.

Mặc dù các Mô hình ngôn ngữ lớn (LLM) hiện nay có khả năng tổng hợp ngôn ngữ rất tốt, việc áp dụng trực tiếp chúng vào các bài toán chuyên biệt thường bị hạn chế bởi:
* **Hiện tượng ảo giác (Hallucination)**: LLM tự bịa đặt ra thông tin khi không chắc chắn. Điều này tối kỵ trong tư vấn tuyển sinh đại học (ví dụ: sai lệch học phí, thời hạn tuyển sinh).
* **Tri thức tĩnh**: LLM không sở hữu thông tin nội bộ được cập nhật liên tục của nhà trường.

Dự án **TBD RAG Chatbot** được phát triển nhằm xây dựng một hệ thống chatbot thông minh dựa trên kiến trúc **Retrieval-Augmented Generation (RAG)** để giải quyết các vấn đề trên. Hệ thống đảm bảo mọi câu trả lời đều được truy xuất trực tiếp từ kho ngữ cảnh chính thức của trường (`https://tbd.edu.vn/`), đồng thời sử dụng Google Gemini làm nhân tố tổng hợp câu trả lời tự nhiên, thân thiện.

### 1.2. Đường dẫn Repository
* **GitHub Repository URL**: [https://github.com/CheeseThuong/Chatbot-basic.git](https://github.com/CheeseThuong/Chatbot-basic.git)
* **Nhánh phát triển**: `main`

---

## 2. Phân tích yêu cầu hệ thống (System Requirements)

### 2.1. Yêu cầu chức năng (Functional Requirements)
1. **Giao diện Chat trực quan**: Cho phép người dùng gửi câu hỏi, hiển thị câu trả lời từ AI theo thời gian thực và đính kèm chính xác nguồn trích dẫn (URL hoặc file tài liệu).
2. **Quản trị Ingest dữ liệu (Admin Panel)**:
   * Cho phép Admin thực hiện đồng bộ danh sách Seed URLs chính thức từ website trường về máy cục bộ.
   * Hỗ trợ tải lên (Upload) trực tiếp các tệp tài liệu nội bộ (.txt, .pdf, .docx, .md).
   * Chế độ **Rebuild Index**: Cho phép xóa toàn bộ dữ liệu vector và nạp lại từ đầu.
3. **Cơ chế Viết lại câu hỏi (Query Rewriting)**: Hệ thống phải tự động phân giải các đại từ liên kết ở câu hỏi sau (ví dụ: *"ngành đó"*, *"học phí này"*) dựa trên lịch sử hội thoại trước đó.
4. **Cơ chế Fallback an toàn**: Nếu câu hỏi của người dùng nằm ngoài cơ sở dữ liệu hoặc điểm tương đồng vector quá thấp, hệ thống phải kích hoạt thông báo lỗi tĩnh đã chuẩn bị trước để tránh việc AI tự suy diễn thông tin.

### 2.2. Yêu cầu phi chức năng (Non-Functional Requirements)
1. **Độ chính xác thông tin**: Tuyệt đối không bịa đặt các số liệu quan trọng về học phí, chính sách tuyển sinh hay hotline liên hệ.
2. **Hiệu năng & Tốc độ**: Thời gian phản hồi trung bình cho một câu hỏi RAG thông thường phải dưới 3 giây.
3. **Khả năng hoạt động ngoại tuyến cục bộ (Local-First)**: Việc tiền xử lý dữ liệu, lưu trữ cơ sở dữ liệu vector (ChromaDB) được thực hiện hoàn toàn cục bộ trên máy chủ để tối ưu tốc độ và quyền riêng tư dữ liệu.
4. **Bảo mật**: Chỉ chấp nhận nạp dữ liệu từ whitelist tên miền chính thức của nhà trường, chặn tất cả các yêu cầu nạp từ URL lạ.

---

## 3. Kiến trúc Hệ thống & Luồng xử lý (System Architecture)

Hệ thống được phát triển theo mô hình Client-Server độc lập, sử dụng các công nghệ hiện đại và tối ưu hiệu suất.

```
+--------------------------------------------------------------------------------+
|                                  MÁY KHÁCH (CLIENT)                            |
|  React 18 + TypeScript + Vite                                                 |
|  - ChatPanel & SuggestedQuestions (Hỏi đáp & gợi ý câu hỏi)                    |
|  - AdminPanel (Đồng bộ, tải tài liệu & nạp dữ liệu cục bộ)                     |
+-----------------------+-----------------------------^--------------------------+
                        | HTTP POST /api/chat         | JSON Response
                        v                             |
+-----------------------------------------------------+--------------------------+
|                                 MÁY CHỦ BACKEND (FastAPI)                      |
|                                                                                |
|   +-------------------+      +-------------------+      +-------------------+  |
|   |   ResponseCache   |      | ConversationStore |      |  DocumentLoader   |  |
|   |  (Cache RAM TTL)  |      |   (In-Memory DB)  |      |  (Cào web & File) |  |
|   +---------+---------+      +---------+---------+      +---------+---------+  |
|             |                          |                          |            |
|             v                          v                          v            |
|   +-------------------------------------------------------------------------+  |
|   |                           RAG Pipeline Coordinator                      |  |
|   |  - Phân loại ý định (Intent Classification)                             |  |
|   |  - Viết lại câu hỏi (Query Rewriting)                                   |  |
|   |  - Tìm kiếm tương đồng ngữ nghĩa (Cosine distance threshold = 0.65)     |  |
|   |  - Kịch bản Fallback cục bộ thông minh (Resilient Intelligence)         |  |
|   +-------------------+-------------------------------------+---------------+  |
|                       |                                     |                  |
+-----------------------|-------------------------------------|------------------+
                        | API Call                            | DB Query
                        v                                     v
+-----------------------+------------------+   +--------------+------------------+
|                    GOOGLE GEMINI API     |   |          LOCAL CHROMADB         |
|  - gemini-2.5-flash / gemini-3.5-flash   |   |  - Persistent storage           |
|  - gemini-embedding-001                  |   |  - HNSW Index (Cosine space)    |
+------------------------------------------+   +---------------------------------+
```

---

## 4. Chi tiết hiện thực mã nguồn (Implementation Details)

### 4.1. Cấu trúc thư mục dự án
Hệ thống được tổ chức khoa học với cấu trúc module rõ ràng:
* **`/backend`**: Mã nguồn máy chủ FastAPI.
  * **`app/main.py`**: Điểm khởi động ứng dụng, thiết lập CORS và định tuyến.
  * **`app/config.py`**: Quản lý biến môi trường qua `pydantic-settings`, cấu hình logging xoay vòng (rotating logging).
  * **`app/gemini_client.py`**: Đóng gói các hàm gọi API Gemini (Embedding, Generation, Query Rewriting) với cơ chế tự động thử lại (retry với exponential backoff).
  * **`app/vector_store.py`**: Quản lý ChromaDB, thực hiện phân tích vector tương đồng, thêm dữ liệu theo batch (Batch size = 30) và chống nạp trùng lặp.
  * **`app/document_loader.py`**: Trích xuất nội dung từ các file (.pdf, .txt, .docx, .md) và cào web (BeautifulSoup) với bộ lọc Whitelist Domain.
  * **`app/chunker.py`**: Chia văn bản bằng `RecursiveCharacterTextSplitter`.
  * **`app/hasher.py`**: Sinh ID chunk xác định duy nhất bằng thuật toán SHA-256.
  * **`app/conversation_store.py`**: Bộ nhớ lịch sử trò chuyện an toàn luồng (thread-safe lock) lưu trữ trong RAM.
  * **`app/rag_pipeline.py`**: Bộ điều phối luồng xử lý câu hỏi RAG chính.
* **`/frontend`**: Mã nguồn giao diện React.
  * **`src/components`**: Giao diện chat (`ChatPanel`, `MessageBubble`), hiển thị nguồn trích dẫn (`SourcePanel`), trạng thái hệ thống (`StatusIndicator`), quản trị (`AdminPage`).
  * **`src/services/api.ts`**: Khai báo gọi API Backend bằng Fetch API tích hợp Timeout Controller.

### 4.2. Các thuật toán & Kỹ thuật tối ưu cốt lõi

#### A. Smart Character Text Splitting (`chunker.py`)
Thay vì chia nhỏ văn bản theo độ dài ký tự ngẫu nhiên làm rách câu và mất ngữ nghĩa, hệ thống sử dụng `RecursiveCharacterTextSplitter` từ thư viện LangChain để phân tách văn bản tuần tự tại các ranh giới:
1. Xuống dòng kép (`\n\n`) -> Đoạn văn.
2. Xuống dòng đơn (`\n`) -> Dòng.
3. Dấu chấm (`.`) -> Câu.
4. Khoảng trắng (` `) -> Từ.
Cấu hình tối ưu được thiết lập: `CHUNK_SIZE = 800` ký tự (đủ chứa thông tin một câu hỏi tuyển sinh thông thường) và `CHUNK_OVERLAP = 150` ký tự (đảm bảo không mất ngữ nghĩa giữa các chunk liền kề).

#### B. Chống nạp trùng lặp dữ liệu (`hasher.py` & `vector_store.py`)
Mỗi chunk khi nạp vào hệ thống được gán một ID duy nhất được tạo ra theo công thức:
$$\text{ID} = \text{SHA-256}(\text{source} + \text{chunk\_index} + \text{content}[:100])[:16]$$
Trước khi tiến hành nạp mới hoặc gọi API Embedding, hệ thống thực hiện kiểm tra nhanh ID này trong ChromaDB:
* Nếu ID đã tồn tại và hash nội dung trùng khớp: Hệ thống lập tức bỏ qua (Skip).
* Nếu ID chưa tồn tại hoặc nội dung thay đổi: Tiến hành Embedding và cập nhật (Upsert).
Điều này giúp tối ưu hóa dung lượng lưu trữ vector database và tiết kiệm tối đa số lượng API token gọi tới Google Cloud.

#### C. Lọc tương đồng vector bằng Cosine Distance (`vector_store.py` & `config.py`)
Khi thực hiện truy vấn, câu hỏi được nhúng thành vector bằng mô hình `gemini-embedding-001`. Cơ sở dữ liệu ChromaDB sử dụng index HNSW cấu hình không gian khoảng cách Cosine (`hnsw:space = cosine`):
* Giá trị khoảng cách nằm trong khoảng $[0, 1]$ (với 0 là trùng khớp hoàn toàn, 1 là khác biệt hoàn toàn).
* Thiết lập ngưỡng khoảng cách tối đa: `RELEVANCE_DISTANCE_THRESHOLD = 0.65`.
* Mọi chunk có khoảng cách truy vấn lớn hơn 0.65 sẽ bị loại bỏ khỏi danh sách ngữ cảnh gửi cho LLM.

#### D. Cập nhật và lưu đệm phản hồi (`ResponseCache`)
Nhằm tăng tốc phản hồi đối với các câu hỏi lặp lại của người dùng, hệ thống tích hợp bộ nhớ đệm `ResponseCache` dạng Key-Value trong bộ nhớ RAM của Backend:
* Khóa cache (Cache Key) được sinh thông minh bằng thuật toán băm SHA-256 từ sự kết hợp của: *Câu hỏi độc lập, tổng số document trong DB, hash dữ liệu FAQ hiện tại, model ID đang sử dụng và phiên bản prompt*.
* Thời gian tồn tại của cache (TTL) là 10 phút. Nếu có bất kỳ sự thay đổi nào về số lượng tài liệu trong DB hoặc cập nhật file FAQ nội bộ, cache cũ sẽ tự động hết hạn, đảm bảo tính cập nhật dữ liệu.

#### E. Viết lại câu hỏi hội thoại (Query Rewriting)
Để xử lý các câu hỏi nối tiếp có sử dụng đại từ liên kết (như *"học phí ngành đó"*), hệ thống sử dụng một prompt đặc tả hướng dẫn Gemini (ở temperature = 0.0 để tránh sáng tạo tự do) phân giải các đại từ dựa vào tối đa 6 tin nhắn hội thoại gần nhất trong lịch sử để tạo ra câu hỏi độc lập (standalone query). Việc viết lại chỉ được kích hoạt khi câu hỏi chứa các từ khóa chỉ định cụ thể, giúp giảm thiểu độ trễ API.

#### F. Cơ chế Fallback cục bộ thông minh (Resilient Intelligence)
Để đảm bảo hệ thống luôn phản hồi trong mọi tình huống (kể cả khi mất kết nối internet tới Gemini hoặc tài khoản bị giới hạn quota), backend được tích hợp 3 cấp độ Fallback linh hoạt:
1. **Fallback 1 (Khớp FAQ cục bộ)**: Nếu câu hỏi khớp tương đồng cao với file `curated_faq.json` lưu trữ cục bộ, hệ thống trả về ngay câu trả lời trực tiếp mà không cần gọi LLM (tiết kiệm 100% thời gian gọi AI).
2. **Fallback 2 (Trích xuất văn bản vector trực tiếp)**: Nếu kết nối Gemini API bị gián đoạn nhưng ChromaDB vẫn hoạt động bình thường, hệ thống sẽ trích xuất trực tiếp đoạn văn bản thô tìm thấy kèm tiêu đề tài liệu và URL trang web để hiển thị cho người dùng, thay vì báo lỗi hệ thống.
3. **Fallback 3 (Static Fallback)**: Trả về thông báo tĩnh đã cấu hình trước hướng dẫn liên hệ hotline phòng tuyển sinh.

---

## 5. Danh sách đầu cuối API (API Endpoints)

Backend FastAPI cung cấp các đầu cuối API chuẩn JSON (được mã hóa UTF-8 trực tiếp qua `UnicodeJSONResponse` để hiển thị tiếng Việt không bị escape thành mã ASCII):

### 5.1. Nhóm API Chat & Hỏi đáp
* **`POST /api/chat`**:
  * **Mô tả**: Nhận câu hỏi và trả về câu trả lời từ RAG Pipeline.
  * **Payload**: `{ "question": "string", "conversation_id": "string (optional)" }`
  * **Phản hồi**: 
    ```json
    {
      "answer": "Câu trả lời của chatbot...",
      "sources": [
        {
          "title": "Học phí đại học TBD",
          "source": "https://tbd.edu.vn/tuyen-sinh/hoc-phi/",
          "source_type": "official_website",
          "snippet": "Đoạn văn bản trích dẫn...",
          "distance": 0.1245
        }
      ],
      "has_context": true,
      "retrieved_count": 1,
      "conversation_id": "uuid-string-xxxx"
    }
    ```

### 5.2. Nhóm API Quản trị & Nạp dữ liệu (Ingest)
* **`POST /api/ingest/urls`**: Nạp danh sách các URL tuyển sinh được cung cấp (phải thuộc whitelist domain `tbd.edu.vn`).
* **`POST /api/ingest/files`**: Nạp các tệp tin tài liệu được tải lên từ máy khách (Hỗ trợ PDF, Word, Markdown, Text).
* **`POST /api/ingest/local`**: Đồng bộ nạp toàn bộ các trang web đã tải về máy chủ và file FAQ cục bộ vào database.
* **`POST /api/ingest/rebuild`**: Xóa toàn bộ ChromaDB và nạp lại từ đầu.
* **`POST /api/admin/sync/seed-urls`**: Đồng bộ tải nội dung của 10 trang tuyển sinh hạt giống chính thức về lưu trữ cục bộ dạng JSON.

### 5.3. Nhóm API Giám sát trạng thái (Health)
* **`GET /api/health`**: Trả về trạng thái hoạt động của hệ thống, số lượng tài liệu đang có trong vector database và các model ID đang được sử dụng.

---

## 6. Kết quả kiểm thử & Đánh giá (Testing & Validation)

Hệ thống được kiểm thử tự động và thủ công dựa trên 8 kịch bản nghiệp vụ thực tế:

1. **Kiểm thử Hỏi học phí ngành CNTT**:
   * *Câu hỏi*: "Học phí ngành Công nghệ thông tin là bao nhiêu?"
   * *Kết quả*: Bot trích xuất chính xác con số học phí từ dữ liệu đã nạp, hiển thị nguồn URL rõ ràng.
2. **Kiểm thử Liệt kê ngành học**:
   * *Câu hỏi*: "Trường có những ngành học nào?"
   * *Kết quả*: Liệt kê danh sách các ngành học, định dạng văn bản rõ ràng, dễ đọc.
3. **Kiểm thử Học bổng tuyển sinh**:
   * *Câu hỏi*: "Trường có chính sách học bổng thế nào?"
   * *Kết quả*: Trích xuất chính xác các chương trình học bổng của TBD (như học bổng 100%, 50%), không bịa đặt loại học bổng lạ.
4. **Kiểm thử Câu hỏi ngoài ngữ cảnh (Out of Scope)**:
   * *Câu hỏi*: "Công thức nấu phở bò là gì?"
   * *Kết quả*: Hệ thống lọc khoảng cách Cosine nhận diện không có dữ liệu liên quan, lập tức kích hoạt bộ lọc và trả về thông báo lỗi tĩnh. Tuyệt đối không gọi Gemini sinh nội dung nấu ăn.
5. **Kiểm thử Viết lại câu hỏi liên kết (Follow-up)**:
   * *Bước 1*: Gửi câu hỏi "Khoa Công nghệ thông tin đào tạo những gì?"
   * *Bước 2*: Gửi câu hỏi tiếp theo "Học phí ngành đó ra sao?"
   * *Kết quả*: Câu hỏi bước 2 được backend viết lại thành công thành: *"Học phí ngành Công nghệ thông tin tại Trường Đại học Thái Bình Dương ra sao?"* và trả về đúng thông tin học phí.
6. **Kiểm thử Bảo mật Ingest**:
   * *Thao tác*: Gửi yêu cầu cào dữ liệu URL `https://google.com/`.
   * *Kết quả*: Hệ thống chặn lập tức tại tầng backend, trả về mã trạng thái `422 Unprocessable Entity` do URL không thuộc whitelist domain `tbd.edu.vn`.

---

## 7. Kết luận & Định hướng phát triển (Conclusion & Future Work)

### 7.1. Kết luận
Hệ thống **TBD RAG Chatbot** đã hoàn thành xuất sắc các mục tiêu thiết kế ban đầu:
* Khắc phục triệt để hiện tượng ảo giác của LLM trong bài toán tuyển sinh bằng việc áp dụng kiến trúc RAG nghiêm ngặt cùng Relevance Threshold = 0.65.
* Quy trình xử lý dữ liệu (Smart Chunking, SHA-256 Deduplication, Batch Embedding) giúp hệ thống vận hành trơn tru, tiết kiệm chi phí vận hành API.
* Giao diện người dùng hiện đại, có tính phản hồi cao và tích hợp khu vực quản trị dữ liệu dễ sử dụng.

### 7.2. Định hướng phát triển tương lai
Để phát triển hệ thống thành một sản phẩm thương mại hoàn thiện phục vụ hàng ngàn người dùng cùng lúc, các nâng cấp sau được đề xuất:
1. **Lưu trữ phiên hội thoại dài lâu (Persistent Chat History)**: Di chuyển cơ chế lưu trữ lịch sử in-memory hiện tại sang hệ quản trị cơ sở dữ liệu SQLite (cho quy mô nhỏ) hoặc Redis (cho quy mô lớn) để tránh mất lịch sử khi khởi động lại server.
2. **Hệ thống phân quyền Admin**: Bổ sung tầng xác thực người dùng (OAuth2 / JWT) cho trang quản trị nhằm bảo mật cơ sở dữ liệu tuyển sinh của nhà trường.
3. **Phản hồi dạng luồng (Server-Sent Events)**: Cải tiến API chat hỗ trợ streaming phản hồi, giúp các từ trong câu trả lời hiển thị dần trên giao diện, nâng cao trải nghiệm người dùng tương tự như ChatGPT hay Gemini Web.
4. **Tích hợp kênh liên lạc trực tiếp**: Thêm nút bấm cho phép chuyển tiếp cuộc trò chuyện tới tư vấn viên tuyển sinh thực sự khi chatbot kích hoạt chế độ fallback tĩnh nhiều lần.
