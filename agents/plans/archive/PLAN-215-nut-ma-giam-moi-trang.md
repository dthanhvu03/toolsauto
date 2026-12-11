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
- pytest site (meta_links, store_site_*, tet_outfits): 125 passed (thêm test_floating_voucher_button_on_every_page).
- Playwright 375px sáng/tối + 1280px: trang chủ đầu trang nút ẩn (ô đang hiện), cuộn xuống nút hiện, bấm → cuộn về ô; TikTok bấm → bảng mở có ô dán + FB/IG, nút Đóng đóng được.
- Chờ chủ bot restart store-api để lên web.

- 11/12: chủ bot cho archive → Done.
