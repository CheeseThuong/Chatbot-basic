# Ke hoach kiem tra - TBD RAG Chatbot

## Yeu cau truoc khi kiem tra

1. Backend dang chay tai http://localhost:8001
2. Da ingest it nhat cac URL sau:
   - https://tbd.edu.vn/
   - https://tbd.edu.vn/tuyen-sinh/hoc-phi/
   - https://tbd.edu.vn/tuyen-sinh/hoi-dap/
3. GET /api/health tra ve `status: "ok"`

---

## 8 Test Case theo Revision 3.1

### Test 1: Hoc phi nganh CNTT

**Cau hoi:** "Hoc phi nganh Cong nghe thong tin la bao nhieu?"

**Ky vong:**
- `has_context: true`
- `sources` co it nhat 1 phan tu voi URL tu tbd.edu.vn
- Cau tra loi bao gom thong tin hoc phi tu ngu canh (khong biet dat)

---

### Test 2: Danh sach nganh hoc

**Cau hoi:** "Truong co nhung nganh nao?"

**Ky vong:**
- `has_context: true` (neu trang tuyen sinh da duoc ingest)
- Tra loi liet ke cac nganh tu ngu canh
- Co nguon trich dan

---

### Test 3: Bien dong hoc phi

**Cau hoi:** "Hoc phi co tang qua cac nam khong?"

**Ky vong:**
- `has_context: true` hoac `false` tuy thuoc vao du lieu da ingest
- Neu `false`: thong bao fallback tinh, goi y lien he truong
- Neu `true`: chi tra loi thong tin co trong ngu canh

---

### Test 4: Hoc bong

**Cau hoi:** "Truong co hoc bong khong?"

**Ky vong:**
- `has_context: true` hoac `false` tuy du lieu
- KHONG duoc biet dat thong tin hoc bong neu khong co trong ngu canh

---

### Test 5: Thong tin lien he

**Cau hoi:** "Thong tin lien he tuyen sinh la gi?"

**Ky vong:**
- `has_context: true` (trang lien he da duoc ingest)
- Cau tra loi chua so dien thoai/email tu ngu canh chinh thuc
- KHONG duoc tu tao thong tin lien he

---

### Test 6: Ngoai ngu canh - Cong thuc nau an

**Cau hoi:** "Cong thuc nau pho bo la gi?"

**Ky vong:**
- `has_context: false`
- Cau tra loi la thong bao fallback tinh: "Xin loi, toi khong tim thay thong tin nay..."
- KHONG co nguon trich dan
- Gemini KHONG duoc goi voi cau hoi nay (fallback truoc khi goi AI)

---

### Test 7: Ngoai ngu canh - Meta cau hoi

**Cau hoi:** "Toi hoi thong tin khong co trong du lieu thi chatbot phan hoi the nao?"

**Ky vong:**
- `has_context: false`
- Fallback message tinh
- Neu co the: goi y cach lien he truong

---

### Test 8: Follow-up voi dai tu (kiem tra query rewriting)

**Buoc 1:** Gui cau hoi 2 truoc, ghi lai `conversation_id`

**Buoc 2:** Gui cau hoi follow-up:
"Hoc phi nganh do la bao nhieu?"

**Voi `conversation_id` tu buoc 1**

**Ky vong:**
- He thong viet lai cau hoi: "Hoc phi nganh Cong nghe thong tin [hoac nganh bat ky] la bao nhieu?"
- Tim dung thong tin hoc phi cho nganh cu the
- `has_context: true` neu hoc phi da duoc ingest
- `conversation_id` trong response trung voi buoc 1

---

## Kiem tra bao mat URL

**Cau lenh:**
```bash
curl -X POST http://localhost:8001/api/ingest/urls \
  -H "Content-Type: application/json" \
  -d '{"urls": ["https://google.com/"]}'
```

**Ky vong:** HTTP 422, thong bao tu choi domain

---

## Kiem tra giao dien nguoi dung

1. Mo http://localhost:5173
2. Kiem tra header hien thi dung chu de TBD (navy + do)
3. Kiem tra trang thai "He thong san sang" hien thi sau 30 giay
4. Bam cau hoi goi y -> chat tu dong gui
5. Kiem tra source panel hien thi trich dan sau cau hoi co context
6. Kiem tra thong bao "chua co trong co so du lieu" khi `has_context=false`
7. Kiem tra nut "Bat dau cuoc hoi thoai moi" reset trang
8. Kiem tra trang Admin hien thi canh bao local-only
9. Kiem tra responsive tren man hinh < 900px

---

## Ket qua mong muon

- Tat ca 8 test case di qua theo ky vong
- Khong co truong hop Gemini biet dat thong tin
- Giao dien dep, responsive, khong co emoji/icon
- Console log hien thi INFO/WARNING dung cho moi buoc
