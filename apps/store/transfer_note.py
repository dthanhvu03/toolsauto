"""Nội dung chuyển khoản nạp ví dạng «Pham Van Nghia gui tien», «Le Thi Lan chuyen khoan», «Vo Minh Huy ck»…
(chủ bot yêu cầu 23/12: đuôi đổi nhiều kiểu, không chỉ «gui tien»).

Tên không dấu, ghép họ + đệm + tên cùng giới cho tự nhiên; cả câu tối đa ``MAX_LEN`` ký tự (nhiều app ngân hàng cắt
nội dung QR dài hơn 25). Ngân hàng hay đổi hoa/thường, chèn dấu chấm, thêm tiền tố — khớp bằng ``squash``.
"""

from __future__ import annotations

import re
import secrets
import unicodedata

SUFFIXES = ("gui tien", "chuyen tien", "chuyen khoan", "ck", "nap tien", "thanh toan", "tra tien")
MAX_LEN = 25

SURNAMES = ("Nguyen", "Tran", "Le", "Pham", "Hoang", "Huynh", "Phan", "Vu", "Vo", "Dang", "Bui", "Do", "Ho", "Ngo",
            "Duong", "Ly", "Dinh", "Truong", "Mai", "Cao")
MALE_MIDDLE = ("Van", "Duc", "Minh", "Huu", "Quang", "Thanh", "Cong", "Gia", "Tuan", "Quoc")
MALE_GIVEN = ("An", "Anh", "Bao", "Binh", "Cuong", "Dat", "Dung", "Duy", "Hai", "Hieu", "Hoa", "Hung", "Huy", "Khang",
              "Khoa", "Kien", "Lam", "Long", "Luan", "Nam", "Nghia", "Phat", "Phong", "Phuc", "Quan", "Son", "Tai",
              "Tam", "Thang", "Thinh", "Toan", "Trung", "Tung", "Viet", "Vinh", "Hau", "Loc", "Sang", "Thai", "Vu")
FEMALE_MIDDLE = ("Thi", "Ngoc", "Thu", "Kim", "Bich", "Thuy", "My", "Hong", "Thanh")
FEMALE_GIVEN = ("Anh", "Chi", "Diep", "Dung", "Giang", "Ha", "Hang", "Hanh", "Hien", "Hoa", "Hue", "Huong", "Lan",
                "Linh", "Loan", "Mai", "Nga", "Ngan", "Nhung", "Nhi", "Oanh", "Phuong", "Quynh", "Tam", "Thao", "Trang",
                "Trinh", "Tuyet", "Uyen", "Van", "Vy", "Yen", "Ly", "Nhu", "Tien", "Tram")


def random_note() -> str:
    """Một câu ngẫu nhiên vừa ``MAX_LEN``. Chọn bằng ``secrets`` như mã NAP cũ (không đoán trước được)."""
    while True:
        surname = secrets.choice(SURNAMES)
        if secrets.randbelow(2):
            middle, given = secrets.choice(MALE_MIDDLE), secrets.choice(MALE_GIVEN)
        else:
            middle, given = secrets.choice(FEMALE_MIDDLE), secrets.choice(FEMALE_GIVEN)
        if given in (middle, surname):  # «Ly Thi Ly», «Vu Van Vu» nghe không tự nhiên
            continue
        note = f"{surname} {middle} {given} {secrets.choice(SUFFIXES)}"
        if len(note) <= MAX_LEN:
            return note


def squash(text: str) -> str:
    """Bỏ dấu, chỉ giữ chữ + số, viết hoa: «PHAM.VAN NGHIA gui-tien», «Phạm Văn Nghĩa gửi tiền» và
    «Pham Van Nghia gui tien» như nhau (khách gõ tay có dấu, ngân hàng giữ dấu vẫn khớp)."""
    text = (text or "").replace("đ", "d").replace("Đ", "D")
    plain = "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^A-Z0-9]", "", plain.upper())
