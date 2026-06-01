# TBD RAG Chatbot

Chatbot ho tro tuyen sinh chinh thuc cho Truong Dai hoc Thai Binh Duong (TBD University).
Su dung kien truc Retrieval-Augmented Generation (RAG) voi Gemini va ChromaDB.

---

## Kien truc he thong

```
Nguoi dung
    |
    | HTTP (React TypeScript - Vite)
    v
Frontend (localhost:5173)
    |
    | HTTP POST /api/chat (proxied)
    v
Backend (FastAPI - localhost:8001)
    |
    |---> ResponseCache (RAM)           <- Cache cau hoi trung lap (TTL 10m)
    |---> needs_query_rewrite()         <- Kiem tra co can rewrite hay khong
    |---> rewrite_query_with_history()  <- Viet lai cau hoi follow-up
    |---> doi_sach_FAQ_truc_tiep()      <- Khop FAQ nhanh (Fast path)
    |---> embed_query()                 <- Gemini RETRIEVAL_QUERY
    |---> ChromaDB (cosine distance)    <- Tim chunk tu file website cuc bo
    |---> Kiem tra RELEVANCE_THRESHOLD  <- Loc chunk khong lien quan
    |---> generate_answer()             <- Gemini sinh cau tra loi (Timeout 10s)
    v
Cau tra loi kem nguon trich dan
```

### Cac thanh phan chinh

| Thanh phan | Cong nghe | Mo ta |
|---|---|---|
| Backend | Python FastAPI | API server xu ly tat ca logic |
| Frontend | React TypeScript + Vite | Giao dien chatbot |
| Vector DB | ChromaDB (persistent) | Luu tru va truy xuat embedding |
| LLM | Gemini (qua Google GenAI SDK) | Sinh cau tra loi |
| Embedding | gemini-embedding-001 | Nhung van ban thanh vector |

---

## Cai dat va Chay

### Yeu cau

- Python 3.10 tro len
- Node.js 18 tro len
- Google Gemini API key (lay tu https://aistudio.google.com/)

### 1. Cai dat Backend

```bash
# Di chuyen vao thu muc backend
cd backend

# Tao moi truong ao Python
python -m venv venv

# Kich hoat moi truong ao
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

# Cai dat thu vien
pip install -r requirements.txt
```

### 2. Cau hinh bien moi truong

```bash
# Sao chep file mau
copy .env.example .env    # Windows
cp .env.example .env      # macOS/Linux

# Mo file .env va dien GEMINI_API_KEY cua ban
# GEMINI_API_KEY=AIza...
```

**Luu y model:** Mac dinh la `gemini-3.5-flash`. Neu tai khoan cua ban khong ho tro model nay,
thay bang `GEMINI_MODEL_ID=gemini-2.5-flash` trong file `.env`.

### 3. Chạy Backend

```bash
cd backend
venv\Scripts\activate
uvicorn app.main:app --host 0.0.0.0 --port 8001
```

Backend sẽ chạy tại: http://localhost:8001
API tài liệu Swagger: http://localhost:8001/api/docs

### 4. Cài đặt Frontend

```bash
cd frontend
npm install
```

### 5. Chạy Frontend

```bash
cd frontend
npm run dev
```

Frontend sẽ chạy tại: http://localhost:5173

---

## Nạp Dữ Liệu Cục Bộ (Local-First Ingestion)

Chatbot sử dụng mô hình RAG lai ghép ưu tiên dữ liệu cục bộ (Local-first Hybrid RAG). Quá trình nạp dữ liệu gồm hai giai đoạn độc lập:

### Bước 1: Đồng bộ dữ liệu Website về máy cục bộ
Truy cập giao diện quản trị hoặc chạy CLI script để lưu dữ liệu trang web thành file JSON/MD cục bộ:

**Cách 1: Sử dụng CLI script độc lập (Khuyên dùng)**
```bash
cd backend
venv\Scripts\activate
python scripts/sync_and_ingest_official_data.py
```

**Cách 2: Qua giao diện Admin**
1. Mở http://localhost:5173, chọn "Quản trị".
2. Bấm "Đồng bộ danh sách Seed URLs" để tải nội dung của 10 trang tuyển sinh chính thức về thư mục `backend/data/raw/web_pages/`.

**Cách 3: Qua curl**
```bash
# Đồng bộ danh sách trang hạt giống
curl -X POST http://localhost:8001/api/admin/sync/seed-urls
```

### Bước 2: Nạp dữ liệu cục bộ vào CSDL Vector (ChromaDB)
Sau khi đã có file cục bộ và tệp tin curated_faq.json, nạp dữ liệu vào database:

**Cách 1: Qua giao diện Admin**
1. Mở trang "Quản trị".
2. Tích chọn "Chế độ Rebuild" (hoặc bỏ tích nếu muốn dùng nạp Incremental).
3. Bấm "Nạp dữ liệu cục bộ".

**Cách 2: Qua curl**
```bash
# Nạp dữ liệu ở chế độ Rebuild (Xóa hết nạp lại)
curl -X POST http://localhost:8001/api/ingest/local \
  -H "Content-Type: application/json" \
  -d '{"rebuild": true}'
```

---

## Kiểm tra hệ thống

```bash
# Kiểm tra trạng thái hệ thống
curl http://localhost:8001/api/health

# Thử nghiệm câu hỏi tuyển sinh có ngữ cảnh
curl -X POST http://localhost:8001/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question": "Học phí của trường như thế nào?"}'

# Thử nghiệm câu hỏi ngoài ngữ cảnh (Kỳ vọng fallback tĩnh)
curl -X POST http://localhost:8001/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question": "Công thức nấu phở bò là gì?"}'
```

---

## Tinh nang chinh

### Smart Chunking (RecursiveCharacterTextSplitter)
Van ban duoc tach tai ranh gioi ngu nghia (doan van -> cau -> khoang trang).
Tranh cat giua cau lam mat ngu canh. Cau hinh qua `CHUNK_SIZE` va `CHUNK_OVERLAP`.

### Lich su hoi thoai (Chat History)
Moi cuoc hoi thoai co `conversation_id` duy nhat.
Lich su giup hieu cau hoi follow-up nhu "nganh do", "hoc phi do", "chuong trinh nay".
Giu toi da `MAX_HISTORY_MESSAGES` tin nhan gan nhat (mac dinh 10).

### Query Rewriting
Truoc khi tim kiem ChromaDB, cau hoi follow-up duoc viet lai thanh cau hoi doc lap.
Vi du: "nganh do" -> "nganh Cong nghe thong tin tai TBD".
Giup ChromaDB tim dung noi dung can thiet.

### Strict RAG Fallback
Neu khong tim thay context hop le:
- Tra ve thong bao co dinh (tieng Viet): "Xin loi, toi khong tim thay thong tin nay..."
- KHONG de Gemini biet dat thong tin
- `has_context: false` trong response

### Duplicate Prevention
Moi chunk co ID xac dinh bang SHA-256(source + index + content).
Chunk trung lap se bi bo qua khi ingest lai.

### Bao mat URL
Chi chap nhan URL tu `https://tbd.edu.vn/`.
Khong crawl de quy. Co timeout va gioi han so trang.

---

## Cau truc thu muc

```
tbd-rag-chatbot/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI entry point
│   │   ├── config.py            # Bien moi truong + logging
│   │   ├── gemini_client.py     # Gemini API wrapper
│   │   ├── vector_store.py      # ChromaDB operations
│   │   ├── document_loader.py   # Load TXT/PDF/DOCX/MD/URL
│   │   ├── chunker.py           # RecursiveCharacterTextSplitter
│   │   ├── hasher.py            # SHA-256 chunk ID
│   │   ├── conversation_store.py # In-memory history
│   │   ├── rag_pipeline.py      # Toan bo luong RAG
│   │   └── routes/
│   │       ├── chat.py          # POST /api/chat
│   │       ├── ingest.py        # POST /api/ingest/*
│   │       └── health.py        # GET /api/health
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   └── src/
│       ├── components/          # React components
│       ├── services/api.ts      # API calls
│       ├── types/index.ts       # TypeScript interfaces
│       └── index.css            # TBD theme CSS
└── docs/
    ├── project-architecture.md
    ├── api-endpoints.md
    └── test-plan.md
```

---

## Han che hien tai

1. Lich su hoi thoai luu trong RAM - mat khi khoi dong lai backend
2. Khong co xac thuc trang Admin - chi dung local
3. Embedding duoc goi mot lan cho tung chunk - ingest lon mat nhieu thoi gian
4. Nguong RELEVANCE_DISTANCE_THRESHOLD=0.65 can dieu chinh sau khi test voi du lieu thuc te
5. Khong ho tro tieng Anh (chi tieng Viet)

## Cai tien tiep theo

- [ ] Luu lich su hoi thoai vao SQLite hoac Redis
- [ ] Them xac thuc cho trang Admin
- [x] Batch embedding de tang toc ingest (da thuc hien voi batch size = 30)
- [ ] Streaming response (SSE) cho cau tra loi dai
- [ ] Them nguon du lieu (cac PDF chinh thuc cua TBD)
- [ ] Dashboard quan tri voi thong ke
