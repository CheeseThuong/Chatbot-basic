# -*- coding: utf-8 -*-
"""
Danh sách các URL chính thức của Trường Đại học Thái Bình Dương (TBD University).
Dùng để nạp dữ liệu (seed ingestion) cho ChromaDB.
"""

ALLOWED_DOMAINS = [
    "tbd.edu.vn",
    "tuyensinh.tbd.edu.vn",
    "dulich.tbd.edu.vn",
    "ktqt.tbd.edu.vn",
    "nnvh.tbd.edu.vn",
    "tktt.tbd.edu.vn",
    "luat.tbd.edu.vn",
    "cntt.tbd.edu.vn",
    "khcb.tbd.edu.vn",
]

SEED_URLS = [
    # Trang tổng quan và tuyển sinh chính
    "https://tbd.edu.vn/",
    "https://tbd.edu.vn/doi-ngu-giang-vien/",
    "https://tuyensinh.tbd.edu.vn/",
    "https://tbd.edu.vn/tuyen-sinh/hoc-phi/",
    "https://tbd.edu.vn/tuyen-sinh/hoi-dap/",
    "https://tbd.edu.vn/tuyen-sinh/hoc-bong-va-ho-tro-tai-chinh/",
    "https://tbd.edu.vn/tuyen-sinh/thong-tin-xet-tuyen/",
    "https://tbd.edu.vn/tuyen-sinh/10-ly-do-chon-tbd/",
    "https://tbd.edu.vn/tuyen-sinh/chon-nganh-hoc/",
    "https://tbd.edu.vn/tuyen-sinh/huong-dan-nhap-hoc/",
    "https://tbd.edu.vn/tuyen-sinh/de-an-tuyen-sinh/",
    "https://tbd.edu.vn/tuyen-sinh/tuyen-sinh-thac-si/",
    "https://tbd.edu.vn/tuyen-sinh/tuyen-sinh-lien-thong-van-bang-2/",
    "https://tbd.edu.vn/chuong-trinh-chat-luong-cao/",
    "https://tbd.edu.vn/khac-biet-giua-cac-chuong-trinh-dao-tao-tbd/",

    # Thông tin trường, đào tạo và sinh viên
    "https://tbd.edu.vn/tam-nhin-su-menh/",
    "https://tbd.edu.vn/chien-luoc/",
    "https://tbd.edu.vn/doi-tac/",
    "https://tbd.edu.vn/cong-khai/",
    "https://tbd.edu.vn/dam-bao-chat-luong/",
    "https://tbd.edu.vn/co-cau-to-chuc/",
    "https://tbd.edu.vn/hoi-dong-truong/",
    "https://tbd.edu.vn/ban-giam-hieu/",
    "https://tbd.edu.vn/ban-quan-ly/",
    "https://tbd.edu.vn/chuong-trinh-dai-hoc/",
    "https://tbd.edu.vn/chuong-trinh-sau-dai-hoc/",
    "https://tbd.edu.vn/chuong-trinh-quoc-te/",
    "https://tbd.edu.vn/hoc-vu/",
    "https://tbd.edu.vn/quy-trinh-quy-dinh/",
    "https://tbd.edu.vn/liem-chinh-hoc-thuat/",
    "https://tbd.edu.vn/sinh-vien/so-tay-sinh-vien/",
    "https://tbd.edu.vn/sinh-vien/ho-tro-toan-dien/",
    "https://tbd.edu.vn/sinh-vien/ky-tuc-xa/",
    "https://tbd.edu.vn/sinh-vien/chuong-trinh-sinh-vien/",
    "https://tbd.edu.vn/sinh-vien/doan-hoi/",
    "https://tbd.edu.vn/sinh-vien/cau-lac-bo/",
    "https://tbd.edu.vn/sinh-vien/thu-vien/",
    "https://tbd.edu.vn/sinh-vien/khu-phuc-hop-the-thao/",
    "https://tbd.edu.vn/sinh-vien/lien-he-dat-lich-hen/",

    # Trang ngành học
    "https://tbd.edu.vn/nganh-hoc/logistics-va-quan-ly-chuoi-cung-ung/",
    "https://tbd.edu.vn/nganh-hoc/truyen-thong-da-phuong-tien/",
    "https://tbd.edu.vn/nganh-hoc/thiet-ke-do-hoa/",
    "https://tbd.edu.vn/nganh-hoc/quan-tri-khach-san/",
    "https://tbd.edu.vn/nganh-hoc/tai-chinh-ngan-hang/",
    "https://tbd.edu.vn/nganh-hoc/du-lich/",
    "https://tbd.edu.vn/nganh-hoc/marketing/",
    "https://tbd.edu.vn/nganh-hoc/quan-tri-kinh-doanh/",
    "https://tbd.edu.vn/nganh-hoc/cong-nghe-thong-tin/",
    "https://tbd.edu.vn/nganh-hoc/cong-nghe-ban-dan/",
    "https://tbd.edu.vn/nganh-hoc/ky-thuat-co-dien-tu/",
    "https://tbd.edu.vn/nganh-hoc/tri-tue-nhan-tao/",
    "https://tbd.edu.vn/nganh-hoc/ky-thuat-phan-mem/",
    "https://tbd.edu.vn/nganh-hoc/ngon-ngu-anh/",
    "https://tbd.edu.vn/nganh-hoc/dong-phuong-hoc/",
    "https://tbd.edu.vn/nganh-hoc/luat/",
    "https://tbd.edu.vn/nganh-hoc/luat-kinh-te/",
    "https://tbd.edu.vn/nganh-hoc/quan-ly-nha-nuoc/",
    "https://tbd.edu.vn/nganh-hoc/ke-toan/",
    "https://tbd.edu.vn/nganh-hoc/quan-ly-van-hoa/",
    "https://tbd.edu.vn/nganh-hoc/khoa-hoc-y-sinh/",
    "https://tbd.edu.vn/nganh-hoc/dieu-duong/",
    "https://tbd.edu.vn/nganh-hoc/tam-ly-hoc/",

    # Tin tuyển sinh và thông báo nổi bật
    "https://tbd.edu.vn/thong-bao/thong-bao-ve-muc-thu-hoc-phi-le-phi-va-cac-quy-dinh-hoan-tra-ho-so-hoc-phi-le-phi-ap-dung-cho-nam-hoc-2026-2027/",
    "https://tbd.edu.vn/tin-tuc/truong-dai-hoc-thai-binh-duong-cong-bo-hon-400-suat-hoc-bong-tuyen-sinh-nam-2026/",
    "https://tbd.edu.vn/tin-tuyen-sinh/thong-bao-tuyen-sinh-lien-thong-dai-hoc-chinh-quy-dot-1-nam-2026/",
    "https://tbd.edu.vn/tin-tuyen-sinh/thong-bao-tuyen-sinh-dao-tao-trinh-do-thac-si-dot-1-2026/",

    # Website khoa
    "https://dulich.tbd.edu.vn/",
    "https://ktqt.tbd.edu.vn/",
    "https://nnvh.tbd.edu.vn/",
    "https://tktt.tbd.edu.vn/",
    "https://luat.tbd.edu.vn/",
    "https://cntt.tbd.edu.vn/",
    "https://khcb.tbd.edu.vn/",
]
