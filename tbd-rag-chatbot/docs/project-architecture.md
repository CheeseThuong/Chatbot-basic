# Kien truc du an - TBD RAG Chatbot

## Tong quan

TBD RAG Chatbot la he thong hoi dap tu dong cho Truong Dai hoc Thai Binh Duong.
Su dung kien truc Retrieval-Augmented Generation (RAG) de dam bao chatbot chi tra loi
tu du lieu chinh thuc da duoc kiem soat, khong biet dat thong tin.

## So do luong du lieu

```
[Nguoi dung]
    | POST /api/chat { question, conversation_id? }
    v
[FastAPI Backend]
    |
    +--[1] ConversationStore.get_history(conversation_id)
    |         -> Lay lich su 10 tin nhan gan nhat
    |
    +--[2] rewrite_query_with_history(question, history)
    |         -> Gemini viet lai cau hoi follow-up thanh doc lap
    |         -> Vi du: "nganh do" -> "nganh CNTT tai TBD"
    |
    +--[3] embed_query(standalone_query)
    |         -> Gemini embedding RETRIEVAL_QUERY
    |         -> Tra ve vector float[]
    |
    +--[4] ChromaDB.query(vector, n_results=5)
    |         -> Tim k chunk gan nhat (cosine distance)
    |
    +--[5] filter_relevant_chunks(chunks, threshold=0.65)
    |         -> Bo qua chunk co distance > 0.65
    |         -> Neu rong: tra ve FALLBACK (khong goi Gemini)
    |
    +--[6] generate_answer(context, question, standalone, history)
    |         -> Gemini sinh cau tra loi tu context
    |         -> System prompt cam biet dat
    |
    +--[7] ConversationStore.add_message(conversation_id, ...)
    |         -> Luu question + answer vao history
    |
    v
[Response] { answer, sources, has_context, retrieved_count, conversation_id }
```

## Luong Ingest

```
[Admin]
    | POST /api/ingest/urls hoac /files
    v
[document_loader.py]
    | Load noi dung (URL/TXT/PDF/DOCX/MD)
    | Kiem tra domain whitelist cho URL
    v
[chunker.py]
    | RecursiveCharacterTextSplitter
    | CHUNK_SIZE=800, OVERLAP=150
    | separators: ["\n\n", "\n", ".", " ", ""]
    v
[hasher.py]
    | Tao chunk_id = sha256(source|index|content[:100])[:16]
    v
[vector_store.py]
    | Kiem tra chunk_id da ton tai?
    |   -> Co: bo qua (duplicate prevention)
    |   -> Khong: embed_document() -> ChromaDB.upsert()
    v
[ChromaDB] (cosine distance, persistent)
```

## Cac module backend

| Module | Chuc nang |
|---|---|
| `config.py` | Load .env, validate API key, setup logging |
| `gemini_client.py` | embed_document, embed_query, rewrite_query_with_history, generate_answer |
| `document_loader.py` | Load TXT/PDF/DOCX/MD/URL, kiem tra domain whitelist |
| `chunker.py` | RecursiveCharacterTextSplitter + metadata |
| `hasher.py` | SHA-256 deterministic chunk ID |
| `vector_store.py` | ChromaDB CRUD, cosine distance, duplicate prevention |
| `conversation_store.py` | In-memory thread-safe history store |
| `rag_pipeline.py` | Dieu phoi toan bo luong RAG |
| `routes/chat.py` | POST /api/chat |
| `routes/ingest.py` | POST /api/ingest/files, /urls, /rebuild |
| `routes/health.py` | GET /api/health |

## Quyet dinh thiet ke quan trong

### Tai sao dung in-memory cho conversation history?
Khong dung `client.chats.create()` vi:
- Ung dung kiem soat hoan toan noi dung truyen cho Gemini
- Co the cat lich su chinh xac theo MAX_HISTORY_MESSAGES
- De dang ngan fallback: khong goi Gemini neu context rong
- Giu code don gian, de debug cho demo local

### Tai sao cosine distance?
- Gemini embedding tao vector normalized
- Cosine phu hop hon Euclidean cho van ban
- Nhat quan voi nguong RELEVANCE_DISTANCE_THRESHOLD

### Tai sao rewrite_query_with_history?
- Cau hoi follow-up dung dai tu: "nganh do", "hoc phi nay" khong khop tot voi ChromaDB
- Viet lai thanh cau hoi day du giup embedding chinh xac hon
- Gemini duoc goi voi temperature=0 cho qua trinh nay (khong sang tao)
