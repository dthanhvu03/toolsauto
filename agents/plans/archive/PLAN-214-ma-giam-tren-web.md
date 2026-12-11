# PLAN-214 — Lấy mã giảm Facebook / Instagram ngay trên web

- Executor: Claude Code (chủ bot giao trực tiếp 10/12/2026, quyền vận hành ADR-067)
- Status: In progress

## Yêu cầu chủ bot (10/12/2026)
- «chỗ mã giảm mxh … cho người dùng dán và tạo mã trên này trả về người dùng mà k cần vào bot luôn»
- «nếu người dùng tạo ở trên này thì không phải hoàn, vào tele thì mới tính hoàn» → link web **không hoàn tiền**.
- «anh sợ chống spam» → chống spam là yêu cầu chính.

## Thiết kế
- `POST /ma-giam` (JSON `{link, kenh: fb|ig, hp}`) trên tên miền site → `{ok, url, voucher, msg, bot}`.
- Link: `an_redir` (affiliate chủ bot, sub_id `WEBMAGIA`, không gắn khách) → AffiPad ký preset `fb_reels`/`ig_reels`
  (cùng cờ `AFFIPAD_FB_VOUCHER_ENABLED` + khoá như Cashbot). **Không qua cầu nối 9224** để web không tranh phiên
  trình duyệt với bot. Chưa bật AffiPad → khối web báo dùng bot, không tạo gì.
- Link rút gọn (s.shopee.vn, shp.ee) đọc ra mã món bằng `resolve_to_product` (đã chặn SSRF).

## Chống spam (nhiều lớp)
1. Link không gắn khách → **dùng chung theo (món, kênh, ngày VN)**: hỏi lại món đã có link không tốn lượt ký.
2. Mỗi IP (CF-Connecting-IP): 20 lượt hỏi / 10 phút; 5 link mới / 10 phút; 20 link mới / ngày.
3. Trần chung 300 link mới / ngày (đếm lưu tệp, restart không reset) — để AffiPad còn lượt cho khách bot.
4. Ký lần lượt từng link, cách nhau ≥ 2 giây; chờ quá 15 giây thì báo «đang đông».
5. Chỉ nhận link món Shopee; JSON ≤ 2 KB; đúng nguồn (Origin cùng tên miền); ô bẫy `hp` ẩn.
6. Phía Cloudflare (chủ bot): mở đường `/ma-giam` trong WAF và đặt luật giới hạn tần suất.

## UX
Khối «Mã giảm Facebook · Instagram» trang chủ: ô dán + 2 nút (FB 24%, IG 22%) → thẻ kết quả: nút «Mở Shopee với mã
…», lưu ý mã giảm (như bot) + lưu ý giỏ hàng, và dòng nhắc «Link này không hoàn tiền — muốn hoàn, lấy link qua bot
Telegram» (deep link món).

## Proof (10/12/2026)
- `store_bot/site/meta_links.py` (MetaLinks), `POST /ma-giam` trong `api_server.py`, khoá AffiPad trong `store_bot/config.py`
  (chỉ khi `AFFIPAD_FB_VOUCHER_ENABLED` bật), khối form ở `home.html` + `app.js` + `app.css`.
- `tests/test_store_site_meta_links.py` 12 test: tắt khi thiếu khoá; link chủ bot sub_id WEBMAGIA; dùng chung theo món/kênh/
  ngày + đọc lại sau restart; chặn link lạ; 5 link mới/IP/10 phút; 20 lượt hỏi/IP; trần ngày + sang ngày; ký cách 2 giây;
  ký lỗi trả link thường không lưu; link rút gọn đọc 1 lần; route: 405/403 Origin/415/413/400/ô bẫy, không ký lần nào.
- Site tests 123 pass. 3 test `test_store_bot.py` (ai-store / FatCat) đã lỗi sẵn ở HEAD (kiểm bằng worktree), không liên quan.
- Ảnh giả lập 320/360/390/620/1280px sáng + tối: không tràn, không cắt chữ; trạng thái đã gắn mã / chưa gắn / giới hạn.
- Chưa gọi AffiPad / Shopee thật. Cần chủ bot: mở `/ma-giam` (POST) trong Cloudflare WAF, đặt luật giới hạn tần suất,
  restart store-api.
- 10/12 live: lượt thử của chủ bot không tới máy chủ (Cloudflare chặn, chỉ thấy 3 lượt «chao shop» của em). Thêm thẻ chờ + báo bị Cloudflare chặn (commit sau 2913c5c8).
- Live 10/12 18:25 VN: chủ bot tạo link FB thật cho 515475275/40425158512 → 200, an_redir sub_id WEBMAGIA, affiliate đúng cấu hình, đủ chữ ký Meta (fb_content_id, encrypted_payload, sm_sig_id, channel_type=fb, REELS); sổ link count=1, voucher=true.
- 10/12: chủ bot chọn một ô dán: nút mã FB/IG nằm dưới ô đầu trang, khối mã giảm chỉ giới thiệu + lưu ý (commit gộp ô).
- 10/12: sắp lại đầu trang chủ (ô dán lên đầu, số liệu xuống dưới ô; bỏ khối mã giảm riêng, lưu ý vào <details>; lịch Tết xuống sau lưới deal). Deal bắt đầu ~1.750px thay vì ~2.470px (390px).
- 10/12: thêm khối lấy mã (voucher_box.html) vào /tet và /flash-sale; sửa Enter ở trang chủ chạy cả hai.

- 11/12: chủ bot cho archive → Done.
