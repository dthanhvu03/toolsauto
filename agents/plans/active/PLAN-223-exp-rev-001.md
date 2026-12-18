# PLAN-223 — EXP-REV-001: link sâu, mã giảm một nguồn, nguồn khách, tra cứu đơn, trang tin cậy, API đối soát

- Executor: Claude Code (chủ bot giao trực tiếp 15/12/2026)
- Căn cứ: đặc tả EXP-REV-001 + GPT review 82/100 (P0 / P1 / P2)
- Trạng thái: code xong, CHƯA restart, CHƯA commit; chờ chủ bot mở Cloudflare và restart

## Khảo sát 15/12 (DB thật chỉ đọc, web thật)
| Đặc tả nói | Thực tế |
|---|---|
| `/ma-giam-gia`, `/hoan-tien` bị Cloudflare chặn | Đúng (403), và máy chủ cũng chưa có hai trang này (404). `/sitemap.xml` và đường dẫn có gạch chéo cuối cũng 403. `/flash-sale`, `/tiktok`, `/tet`, `/ai-store` 200 |
| 402 link | 261 link tạo xong + 69 chưa chọn mã + 72 bị từ chối. Web đang hiện 402 |
| 34 đơn ghi nhận hoàn | 31 hợp lệ, 2 huỷ, 1 bị từ chối. Web đang hiện 34 |
| Mã 24 / 22 / 20% lệch | 24% (Facebook), 22% (Instagram) ghi cứng ở nhiều chỗ. Không thấy «20% tối đa 200.000đ» trong code web / bot |
| Đơn dùng mã không được hoàn | Chỉ đúng với link lấy mã **trên web**. Link bot có mã FB/IG vẫn được hoàn |
| Cần Financial Ledger | Đã có: sổ ví, kỳ thanh toán, rút tiền, khiếu nại tách riêng, tiền số nguyên, idempotency, audit chỉ thêm, chi trả thủ công |
| Nguồn khách | 25/71 khách có mã nguồn |

Tiền (mọi kỳ đã khớp): Shopee chuyển 377.211đ; đã trả khách 188.836đ; còn phải trả 134.569đ; phần còn lại 124.562đ, chưa trừ chi phí khai 1.000.000đ/tháng.

## Đã làm
| Mục | File |
|---|---|
| P0 trang và link sâu: `/ma-giam-gia`, `/hoan-tien`, sitemap, robots, bỏ www và gạch chéo cuối (301), chân trang | `store_bot/site/info.py`, `ui/info.html`, `api_server.py` |
| P0 mã giảm một nguồn | `cashback_bot/offers.py`; đổi ở `storage/db/config/offers.json` |
| P0 nguồn khách first / last touch, UTM web → bot | `cashback_bot/attribution.py`, `start_links.py`, `ui/app.js` |
| P0 đếm lại số công khai | `store_bot/site/proof.py`, `cashback_bot/metrics.py` |
| P1 tra cứu `/tra-cuu` + `/tracuu`, nút khiếu nại `start=hotro` | `cashback_bot/order_lookup.py`, `customer_desk.py` |
| P1 trang `/tin-cay` | `info.py`, `proof.py` (`read_trust`) |
| P1 API chỉ đọc `GET /api/v1/metrics?days=30&format=json\|csv` (tên miền api) | `metrics.py`, `api_server.py` |

## Database (chỉ thêm, không sửa bảng cũ)
Bảng `user_attribution`, `link_attribution`, `order_lookup_codes`; trigger `link_attribution_copy`. Tự tạo khi bot khởi động.
Chạy thử trên bản sao DB thật: 0,2 giây, sổ hoàn tiền và số link không đổi, integrity ok, 25 khách cũ có first-touch.

## Mã nguồn
`tod` Tin Ở Đây, `al` An Linh, `lod` Linh Ở Đây, `un` Uyển Nhi, `hld` Hoa Lệ Đây, `snt40` Sống Nhẹ Tuổi 40.
- Vào thẳng bot: `https://t.me/zt_shopee_bot?start=tod_bai12`
- Qua web: `https://chondogiadung.id.vn/?utm_source=tod&utm_medium=social&utm_campaign=bai12`

Giới hạn: first-touch là lần đầu khách mở bot có mã, không phải lần đầu xem web. Zalo không nhận tham số nên không có nguồn.
Link affiliate trên web không mang nguồn (sub_id dùng để đối soát).

## Triển khai (chủ bot)
1. Cloudflare → Security → WAF: thêm vào luật cho phép `/ma-giam-gia`, `/hoan-tien`, `/tin-cay`, `/tra-cuu` (GET và POST),
   `/sitemap.xml`, và bản có `/` cuối của các trang. SSL/TLS → Edge Certificates: bật Always Use HTTPS (http đang trả 200).
2. `systemctl restart cashback-bot cashback-zalo` rồi mới `systemctl restart store-api` (web gửi mã nguồn thì bot phải hiểu trước).
3. Tuỳ chọn trong `.env`: `STORE_METRICS_TOKEN` (từ 32 ký tự, trống = tắt), `STORE_SITE_OPERATOR`, `STORE_SITE_EMAIL`, `STORE_SITE_PHONE`.

## Checklist sau restart
- [ ] 8 link sâu 200, bản `/` cuối và www 301, sitemap 200
- [ ] Trang chủ 261+ link, 31+ đơn; 24% / 22% giống nhau ở trang chủ, hộp thoại, trang mã giảm, bot
- [ ] Mở link `?start=tod_test`, tạo link, kiểm tra `user_attribution` và `link_attribution`
- [ ] `/tracuu` ra mã, nhập trên `/tra-cuu` ra đúng trạng thái; nút khiếu nại mở mục Hỗ trợ
- [ ] API số liệu: sai khoá 401, đúng khoá 200, `public_mismatch` rỗng

## Rủi ro và rollback
- Template HTML/JS đọc từ đĩa nên đã lên web ngay; đã giữ chạy đúng với mã Python cũ (số 24% / 22% dự phòng, JS chỉ nối nguồn khi máy chủ mới báo).
- Tắt ghi nguồn cho link: `DROP TRIGGER IF EXISTS link_attribution_copy` (bot khởi động lại sẽ tạo lại). Tắt API: xoá `STORE_METRICS_TOKEN`.
- Quay lại hẳn: trả các file ở bảng «Đã làm» về bản cũ, restart ba dịch vụ. Ba bảng mới để nguyên không ảnh hưởng.
- `cashback_bot/service.py`, `messages.py`, `zalo_render.py` đang có phần sửa chưa commit của phiên trước: không `git checkout` cả file.

## Proof
- `tests/test_exp_rev_001.py` 18 test đạt; nhóm web + bot liên quan 215 đạt.
- Toàn bộ store + cashback: 58 lỗi có từ trước khi sửa (đã dựng lại bản cũ để so). Lượt chạy đầy đủ có thêm 1 lỗi do PLAN này (dấu `__` trong JSON), đã sửa và chạy lại nhóm liên quan, chưa chạy lại toàn bộ.
- Playwright 390 / 1280 px trên bản sao DB, chặn mạng: không tràn ngang, không lỗi JS.

## Chưa làm
- Mức trần mã giảm: cần số đã kiểm chứng. Thời gian từ đơn hoàn thành tới ví: DB chưa có mốc đáng tin để công bố.
- Giao diện dashboard (mới có API), cảnh báo chủ động khi số lệch (mới có trong API và log), lượt ghi số 10 phút/lần (ghi khi có người mở web).
- P2: QR Zalo, đồng ý nhận tin riêng, SEO nâng cao. Tắt nhắc sale đã có ở /thongbao.
- Điều khoản affiliate: không xét lại, theo quyết định cũ của chủ bot.

## Kiểm tra web thật 2026-12-15 (sau restart 09:24 UTC)

- Đạt: 4 trang mới, `/sitemap.xml`, `/robots.txt` trả 200; canonical/OG đúng; không tràn ngang ở 390px, không lỗi JS; www → 301 với trình duyệt.
- Đạt: DB thật có đủ 3 bảng và trigger, quick_check ok, 25 khách có nguồn; ba service không có lỗi trong log; số công khai 261 link / 31 đơn.
- Đạt: vào web bằng `?utm_source=tod&utm_campaign=kiemtra`, bấm sang bot thì link có `__tod_kiemtra`.
- **Chưa đạt:** `POST /tra-cuu` qua Cloudflare bị 403 trang chặn; cùng yêu cầu gửi thẳng máy chủ trả 404 JSON đúng thiết kế (mã giả). Nút tra cứu chưa dùng được.
- **Chưa đạt:** đường dẫn có `/` cuối bị Cloudflare 403 (máy chủ trả 301 đúng); `http://` vẫn trả 200, chưa sang https.
- Chưa kiểm: `/tracuu` trong bot và tra bằng mã thật (chưa có mã nào được cấp), API số liệu (chưa đặt `STORE_METRICS_TOKEN`, Cloudflare cũng đang chặn đường này).

### Kiểm lại sau khi chủ bot sửa luật Cloudflare (2026-12-15)

- Đạt: `POST /tra-cuu` qua web thật: 2 mã thật trả 200 đúng trạng thái, mã giả trả 404 kèm hướng dẫn; `/ma-giam` vẫn qua được.
- Còn lại: đường dẫn có `/` cuối vẫn 403; `http://` vẫn 200, chưa sang https; API số liệu chưa bật.

### 2026-12-15 — chủ bot chọn bỏ tổng tiền đã hoàn ở `/tin-cay`

- Trang chỉ còn số khách, số lần rút, ngày chuyển gần nhất và thời gian xử lý; `Trust` không đọc số tiền nữa. Cần `systemctl restart store-api`.
- Đã live sau restart 11:25 UTC: `/tin-cay` không còn tổng tiền; `http://` → 301 https; đường dẫn có `/` cuối → 301 về đúng trang.
