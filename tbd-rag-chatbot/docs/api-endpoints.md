# API Endpoints - TBD RAG Chatbot

Base URL: `http://localhost:8001`

---

## GET /api/health

Kiem tra trang thai he thong.

**Response:**
```json
{
  "status": "ok",
  "backend_port": 8001,
  "gemini_configured": true,
  "vector_db_count": 142,
  "collection_name": "tbd_knowledge_base",
  "local_data_ready": true,
  "message": "Backend đang hoạt động"
}
```

Cac gia tri cua `status`:
- `ok`: Gemini da cau hinh + ChromaDB co du lieu
- `degraded`: Gemini thieu cấu hình hoăc ChromaDB trong (can ingest)
- `error`: Loi he thong khong the ket noi ChromaDB

---

## POST /api/chat

Gui cau hoi, nhan cau tra loi tu RAG pipeline.

**Request:**
```json
{
  "question": "Hoc phi nganh CNTT la bao nhieu?",
  "conversation_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

- `question` (bat buoc): Toi da 2000 ky tu
- `conversation_id` (tuy chon): UUID4 tu response truoc. Neu null/bo trong, tao conversation moi.

**Response:**
```json
{
  "answer": "Hoc phi nganh Cong nghe thong tin nam hoc...",
  "sources": [
    {
      "title": "Hoc phi - Truong Dai hoc Thai Binh Duong",
      "source": "https://tbd.edu.vn/tuyen-sinh/hoc-phi/",
      "source_type": "url",
      "snippet": "Hoc phi nganh CNTT nien khoa 2024-2025..."
    }
  ],
  "has_context": true,
  "retrieved_count": 5,
  "conversation_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

- `has_context: false` khi khong tim thay thong tin lien quan
- `sources` rong khi `has_context: false`
- `conversation_id` luon duoc tra ve (dung cho request tiep theo)

**Vi du conversation follow-up:**
```bash
# Lan 1: Hoi ve nganh
curl -X POST http://localhost:8001/api/chat \
  -d '{"question": "Truong co nhung nganh nao?"}'
# -> nhan conversation_id: "abc-123"

# Lan 2: Follow-up dung dai tu
curl -X POST http://localhost:8001/api/chat \
  -d '{"question": "Hoc phi nganh do la bao nhieu?", "conversation_id": "abc-123"}'
# -> He thong tu dong viet lai: "Hoc phi nganh [ten nganh] la bao nhieu?"
```

**Loi:**
- `400`: question rong hoac qua dai
- `422`: Sai dinh dang request
- `500`: Loi he thong
- `503`: Gemini API khong co san

---

## POST /api/ingest/urls

Nap noi dung tu cac URL chinh thuc cua TBD.

**Request:**
```json
{
  "urls": [
    "https://tbd.edu.vn/",
    "https://tbd.edu.vn/tuyen-sinh/hoc-phi/"
  ]
}
```

**Gioi han:**
- Chi chap nhan URL tu `https://tbd.edu.vn/`
- Toi da `MAX_PAGES_PER_INGESTION` URL (mac dinh 20)
- Timeout `URL_REQUEST_TIMEOUT` giay (mac dinh 10)
- Khong crawl de quy

**Response:**
```json
{
  "added": 45,
  "skipped": 3,
  "failed": 0,
  "message": "Da xu ly 2 URL: them 45 chunk moi, bo qua 3 trung lap, 0 that bai."
}
```

**Loi:**
- `422`: URL ngoai domain cho phep hoac vuot gioi han

---

## POST /api/ingest/files

Upload va nap file tai lieu.

**Request:** `multipart/form-data` voi truong `files`

**Ho tro:**
- `.txt`, `.md`, `.markdown`: Van ban thuan
- `.pdf`: PDF (su dung pypdf)
- `.docx`: Word (su dung python-docx)
- Kich thuoc toi da: 10 MB moi file

**Response:**
```json
{
  "added": 28,
  "skipped": 0,
  "failed": 0,
  "message": "Da xu ly 2 file: them 28 chunk moi, bo qua 0 trung lap, 0 that bai."
}
```

---

## POST /api/ingest/rebuild

Xoa toan bo ChromaDB va xay lai tu danh sach URL mac dinh cua TBD.

**Request:** Khong can body

**Response:** Giong IngestResult

**Canh bao:** Toan bo du lieu hien tai bi xoa. Khong the hoan tac.
