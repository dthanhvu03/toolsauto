# PLAN-253 — Link mã phải luôn qua affiliate của chủ bot

Executor: Claude Code (chủ bot yêu cầu 21/12/2026) · Trạng thái: vá và thử trên máy, chờ duyệt commit + khởi động lại bot

- Nguyên nhân: `MAX_LINKS_PER_POST = 30`; link thứ 31 trở đi của bài dài giữ nguyên link kênh nguồn. Từ 22/11: 134 / 1.338 link ở 15 bài (so với nhật ký tạo link).
- Vá `sale_relay.py`: trần 100, vượt trần thì bỏ; đổi không được trả "" (trước trả link gốc); link rút gọn không mở được thì không bọc; chốt chặn cuối gỡ mọi link Shopee không phải của mình; bài hỏng hết link thử lại 5 lượt.
- Vá `voucher.py` (báo mã): link rút gọn được mở rồi ký lại, không ký được thì chỉ gửi mã. Trước đây giữ nguyên; chưa có link của người khác nào bị gửi qua đường này.
- Có sẵn từ trước, không thuộc plan: 2 test `test_cashback_voucher.py` trượt y hệt trên bản 7da218cd.
- Test: thêm 4 bài; sửa 3 bài cũ đang bắt giữ link gốc.
