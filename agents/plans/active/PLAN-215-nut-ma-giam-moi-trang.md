# PLAN-215 — Nút «Lấy mã giảm» nổi trên mọi trang

- Executor: Claude Code (UX, template/CSS/JS) — yêu cầu trực tiếp của chủ bot 10/12/2026
- Liên quan: PLAN-214 (route /ma-giam, ô lấy mã)

## Mục tiêu
Ở trang nào khách cũng bấm được một nút để tạo link mã giảm Facebook/Instagram (không hoàn tiền).

## Scope
- `store_bot/site/__init__.py` `_shell`: thêm `MG_FAB` (nút nổi) và `MG_SHEET` (bảng trượt chứa voucher_box.html).
- Mẫu: home/tet/flash thêm `__MG_FAB__` (đã có ô → nút cuộn tới ô); tiktok/outfits thêm `__MG_FAB__` + `__MG_SHEET__` (nút mở bảng).
- `app.js`: nút nổi cuộn/mở bảng, ẩn nút khi ô lấy mã đang hiện trên màn.
- `app.css`: kiểu nút nổi (xanh lá, trên thanh tab điện thoại) + bảng.
- Test: tests/test_store_site_meta_links.py.

## Ngoài scope
Backend /ma-giam, chống spam, giới hạn — giữ nguyên PLAN-214.

## Proof
(điền sau khi làm)
