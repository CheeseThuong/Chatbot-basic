# Dàn ý Slide Thuyết trình - Seminar Report: TBD RAG Chatbot

Tài liệu này cung cấp cấu trúc chi tiết từng slide phục vụ cho buổi thuyết trình Seminar về dự án **TBD RAG Chatbot** (Hệ thống chatbot tư vấn tuyển sinh đại học dựa trên mô hình RAG).

---

## Slide 1: Trang tiêu đề (Title Slide)
* **Tiêu đề chính**: Xây dựng Chatbot Hỗ trợ Tuyển sinh Đại học Thái Bình Dương (TBD) bằng Kiến trúc Hybrid RAG
* **Dưới tiêu đề**: Kết hợp Google Gemini API & CSDL Vector ChromaDB cục bộ
* **Thông tin người thực hiện**: [Tên học viên / Nhóm thực hiện]
* **Môn học/Chuyên đề**: Seminar Emerging Technologies
* **Đường dẫn Repository**: `https://github.com/CheeseThuong/Chatbot-basic.git`

---

## Slide 2: Đặt vấn đề & Mục tiêu dự án
* **Bài toán thực tế**: 
  * Nhu cầu tìm hiểu thông tin tuyển sinh của thí sinh và phụ huynh là rất lớn, tập trung vào học phí, ngành học, học bổng và thông tin liên hệ.
  * Việc tư vấn thủ công tốn nhiều nguồn lực, phản hồi chậm ngoài giờ hành chính.
* **Hạn chế của Chatbot AI truyền thống (LLM đơn thuần)**:
  * Dễ xảy ra hiện tượng **Ảo giác (Hallucination)** - bịa đặt thông tin tuyển sinh, số điện thoại, học phí.
  * Không cập nhật được dữ liệu nội bộ mới nhất của nhà trường.
* **Mục tiêu**: Xây dựng Chatbot thông minh, phản hồi tức thì, **tuyệt đối không bịa đặt thông tin** và chỉ trích dẫn từ nguồn dữ liệu chính thức (`https://tbd.edu.vn/`).

---

## Slide 3: Tổng quan Kiến trúc RAG (Retrieval-Augmented Generation)
* **Khái niệm RAG**: Sự kết hợp giữa tìm kiếm (Retrieval) thông tin từ cơ sở tri thức cục bộ và sinh câu trả lời (Generation) bằng mô hình ngôn ngữ lớn (LLM).
* **Quy trình hoạt động**:
  1. Người dùng đưa ra câu hỏi.
  2. Hệ thống tìm kiếm các đoạn văn bản (chunks) liên quan nhất trong cơ sở dữ liệu vector.
  3. Đưa câu hỏi kèm các đoạn văn bản tìm được làm ngữ cảnh (context) vào prompt gửi cho LLM.
  4. LLM tổng hợp thông tin từ ngữ cảnh và sinh câu trả lời chính xác, kèm nguồn trích dẫn.

---

## Slide 4: Sơ đồ Kiến trúc Hệ thống (System Architecture)
* **Mô tả sơ đồ luồng dữ liệu hai chiều (Frontend - Backend - VectorDB/LLM)**:
  * **Frontend**: React (TypeScript) + Vite với giao diện Modern UI, hỗ trợ hiển thị nguồn trích dẫn sinh động.
  * **Backend**: FastAPI đóng vai trò API Gateway, quản lý luồng dữ liệu, session lịch sử trò chuyện và lưu trữ cache.
  * **Mô hình AI & Cơ sở dữ liệu**:
    * Google Gemini API (`gemini-3.5-flash` / `gemini-2.5-flash`) cho việc viết lại câu hỏi và sinh phản hồi.
    * ChromaDB (CSDL Vector dạng Key-Value lưu trữ cục bộ) dùng làm bộ lưu trữ ngữ cảnh tuyển sinh.

---

## Slide 5: Quy trình Nạp dữ liệu (Ingestion Pipeline)
* **Các bước xử lý dữ liệu đầu vào**:
  1. **Load**: Cào dữ liệu từ danh sách URL chính thức hoặc nạp file tài liệu.
  2. **Smart Chunking**: Chia nhỏ văn bản bằng `RecursiveCharacterTextSplitter` (kích thước chunk: 800 ký tự, overlap: 150 ký tự) giúp giữ nguyên ngữ cảnh câu.
  3. **SHA-256 Hashing**: Đánh mã định danh duy nhất cho từng chunk (`sha256(source + index + content)`) để chống nạp trùng lặp.
  4. **Embedding**: Chuyển đổi văn bản thành vector bằng `gemini-embedding-001` (xử lý song song theo lô - Batch Embedding để tăng tốc độ).
  5. **Storage**: Lưu trữ vector vào ChromaDB cục bộ.

---

## Slide 6: Luồng Xử lý Câu hỏi thông minh (Query Pipeline)
* **Các cơ chế tối ưu hóa trải nghiệm người dùng**:
  * **Fast Path (Khớp câu hỏi FAQ trực tiếp)**: Kiểm tra nhanh trong file FAQ cố định để phản hồi ngay lập tức, tiết kiệm tài nguyên AI.
  * **Query Rewriting (Viết lại câu hỏi)**: LLM tự động chuyển các câu hỏi tiếp theo (ví dụ: *"ngành đó"* hoặc *"học bổng ra sao"*) thành câu hỏi đầy đủ ngữ cảnh dựa trên lịch sử hội thoại gần nhất trước khi tìm kiếm vector.
  * **Strict Relevance Threshold**: Áp dụng ngưỡng khoảng cách Cosine (Relevance threshold = 0.65). Nếu độ tương đồng không đạt yêu cầu, chatbot kích hoạt **Static Fallback** mà không cần gọi LLM, đảm bảo tính bảo mật và tiết kiệm chi phí.

---

## Slide 7: Các Tính năng Nổi bật & Bảo mật
* **Domain Whitelisting**: Chỉ cho phép cào dữ liệu từ tên miền được cấu hình trước (`https://tbd.edu.vn/`), chống tấn công nhồi dữ liệu rác.
* **Duplicate Prevention**: Bộ lọc SHA-256 ngăn ngừa việc nạp đè dữ liệu trùng lặp, giữ cho cơ sở dữ liệu vector gọn nhẹ và tối ưu tốc độ truy vấn.
* **In-memory Session Storage**: Theo dõi lịch sử trò chuyện độc lập theo từng `conversation_id`, tự động giới hạn 10 tin nhắn gần nhất để tối ưu hóa context window của LLM.
* **Chế độ Rebuild dữ liệu**: Cho phép xóa toàn bộ cơ sở dữ liệu và nạp lại từ đầu chỉ bằng một thao tác click hoặc lệnh gọi API đơn giản.

---

## Slide 8: Kịch bản Kiểm thử & Kết quả (Test Plan & Demo)
* **8 trường hợp kiểm thử cốt lõi**:
  * *Test 1 - 5*: Các câu hỏi trong ngữ cảnh (học phí CNTT, danh sách ngành học, chính sách học bổng, thông tin liên hệ). Kết quả: Bot trả lời chính xác, hiển thị đầy đủ URL nguồn trích dẫn.
  * *Test 6 - 7*: Các câu hỏi ngoài ngữ cảnh (công thức nấu ăn, câu hỏi meta). Kết quả: Kích hoạt thông báo Fallback tĩnh lập tức, không sinh ảo giác.
  * *Test 8*: Kiểm thử câu hỏi tiếp theo có sử dụng đại từ liên kết hội thoại. Kết quả: Query Rewriting viết lại câu hỏi chính xác và trả về thông tin phù hợp.
* **Kiểm thử bảo mật**: Nạp URL bên ngoài (`google.com`). Kết quả: Hệ thống chặn và trả về lỗi `HTTP 422`.

---

## Slide 9: Hạn chế & Hướng phát triển tương lai
* **Hạn chế hiện tại**:
  * Lịch sử hội thoại lưu trong bộ nhớ tạm RAM (mất khi tắt Server).
  * Chưa tích hợp xác thực tài khoản (Authentication) cho trang Quản trị (Admin).
  * Giao diện quản lý thống kê dữ liệu còn đơn giản.
* **Hướng phát triển tiếp theo**:
  * Lưu trữ lịch sử hội thoại vào Redis hoặc cơ sở dữ liệu SQLite/PostgreSQL để duy trì lâu dài.
  * Thêm phân quyền đăng nhập OAuth2 cho quản trị viên.
  * Áp dụng Server-Sent Events (SSE) để truyền phát (streaming) câu trả lời của AI theo thời gian thực (real-time).

---

## Slide 10: Tổng kết & Hỏi đáp (Q&A)
* **Kết luận**: Dự án đã triển khai thành công một Chatbot RAG đáp ứng tốt các yêu cầu khắt khe về độ chính xác và bảo mật của dữ liệu tuyển sinh trường Đại học Thái Bình Dương.
* **Tài liệu tham khảo chính**:
  * Mô hình RAG (Lewis et al., 2020)
  * Google Gemini Technical Report (2023, 2025)
  * Tài liệu ChromaDB & FastAPI
* **Hỏi & Đáp**: Trân trọng cảm ơn Thầy/Cô và các bạn đã lắng nghe.
