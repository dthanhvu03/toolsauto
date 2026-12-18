# PLAN-235 — Ví hoàn tiền trên web (đăng nhập Google / Telegram / Zalo)

- Executor: Claude Code · Chủ bot duyệt 18/12/2026: «ok em làm tiếp ví hoàn tiền trên web luôn đi»
- Liên quan: PLAN-234 (web Next.js), PLAN-082 (kênh Zalo, channel_identities), PLAN-078 (rút tiền), PLAN-211 (duyệt lô trên dashboard)

## Chủ bot chốt 18/12
- Telegram: nút đăng nhập chính thức (Telegram Login Widget). Chủ bot tự vào @BotFather → /setdomain cho bot cashback → chondogiadung.id.vn.
- Zalo: bot Zalo gửi link đăng nhập dùng một lần (khách gõ «web»).
- Google: ví riêng của web, chung sổ với bot (ID nội bộ âm trong channel_identities, kênh `web_google`; chỉ lưu `sub`, không lưu email / tên).
- Tên miền: chuyển cả web sang Next.js một lần (giai đoạn 4 PLAN-234) khi ví xong; luật đường dẫn giữ webhook / trang Python còn dùng.
- Quản lý rút tiền: lệnh rút từ web vào đúng bảng `cashback_payouts` → duyệt / «đã chuyển» theo lô ở dashboard hiện có (PLAN-211). Không có đường chuyển tiền tự động.

## Kiến trúc
- Tiến trình mới `cashback-web` (`python -m cashback_bot.web_channel`, FastAPI 127.0.0.1:8093, chỉ Next gọi, khoá chung `WEB_CHANNEL_SECRET`).
- Đi qua cùng `CashbackService` như kênh Zalo: dán link, thẻ link, 👛 ví, chọn ngân hàng, rút, điều khoản, đơn hàng, hỗ trợ → web vẽ lại `BotReply` (chữ + nút). Không viết lại luật tiền.
- Bảng mới (thêm, không sửa bảng cũ): `web_sessions` (băm token, hạn 30 ngày), `web_login_tokens` (link Zalo dùng 1 lần, 10 phút), `web_inbox` (mã update âm riêng dải −10^12…).
- Tin bot gửi khách web (đơn ghi nhận, rút tiền…) nằm trong `outbound_messages`; kênh Zalo bỏ qua ID web; web hiện ở mục Thông báo.
- Next: `/dang-nhap`, `/vi`, `/api/tai-khoan/*` (cookie httpOnly Secure SameSite=Lax; chỉ cùng Origin).
- Cờ: `WEB_WALLET_ENABLED` (tắt = /vi báo «sắp mở», API từ chối).

## Đợt
- W1: web_channel (đăng nhập Google / Telegram, phiên, /me, /bot), tách tin Zalo / web, test.
- W2: trang Next /dang-nhap, /vi.
- W3: bot Zalo lệnh «web» → link đăng nhập (restart cashback-zalo, cần duyệt).
- W4: chủ bot làm /setdomain + tạo Google OAuth Client ID; chuyển tunnel (PLAN-234 giai đoạn 4, cần duyệt).

## Chờ chủ bot
- Google Cloud Console → APIs & Services → Credentials → OAuth client ID (Web application), Authorized JavaScript origins: https://chondogiadung.id.vn → gửi Client ID (không cần secret).
- @BotFather → /setdomain → bot cashback → chondogiadung.id.vn.

## W1 + W2 + W3 — đã nạp 18/12 08:21Z (chủ bot duyệt «sao lưu rồi nạp ví web luôn»)
- `cashback_bot/web_channel.py` (mới): WebStore (bảng `web_sessions`, `web_login_tokens`, `web_inbox` tạo bằng CREATE IF NOT EXISTS), kiểm nút Telegram (HMAC, ≤1 ngày), ID token Google (google-auth, iss + aud), FastAPI `/auth/google|telegram|link|logout`, `/me`, `/bot` (chỉ nút «u:…»; 20 thao tác / phút / phiên), HTML trả về đã lọc (chỉ b/i/u/s/code/pre/blockquote + link https).
- `cashback_bot/db.py`: `_channel_scope('zalo')` bỏ ID khách web Google (tin của họ hiện trên web, không gửi nhầm sang Zalo).
- `cashback_bot/zalo_bot.py`: khách gõ «web» → link `/dang-nhap/zalo?t=…` dùng 1 lần 10 phút; chỉ khi `WEB_WALLET_ENABLED` bật.
- Web: `/vi` (số dư, thông báo, bảng thao tác bot, đơn gần đây, đăng xuất), `/dang-nhap` (nút Google + Telegram, hướng dẫn Zalo; tự báo khi script bị chặn), `/dang-nhap/zalo` (bấm nút mới đăng nhập: xem trước link không làm mất link), `/api/tai-khoan/*` (kiểm Origin, cookie `vi_phien` HttpOnly Secure Lax 30 ngày). Nút «Ví hoàn tiền» ở đầu trang → `/vi`. robots chặn `/vi`, `/dang-nhap`.
- Deploy soạn sẵn: `deploy/cashback/cashback-web.service`; `store-web.service` đọc `storage/db/config/store-web.env` (chỉ WEB_CHANNEL_SECRET + WEB_GOOGLE_CLIENT_ID).
- Proof:
  - `tests/test_cashback_web_channel.py` 9 passed (chữ ký Telegram, Google, khoá chung + cờ, ID Google âm không lưu tên, chỉ lưu băm token, đăng xuất, dán link qua lõi bot với update âm ≤ −10^12, nút admin bị chặn, link một lần + hết hạn, tin khách Google không vào Zalo, HTML an toàn, Zalo «web»). `tests/test_cashback_zalo.py` pass. ruff sạch.
  - Bộ `tests/test_cashback_*.py`: 53 lỗi CÓ SẴN (so 4 file v11 / referral / pricing_policy / voucher: HEAD 25 lỗi = bản mới 25 lỗi; test cố định ngày 21/10), cộng 2 lỗi đã ghi (CSV 30 ngày, announce).
  - Thử trọn luồng: bản sao DB cashback + chặn mạng + nguồn giá giả, kênh web 8193 + web 3100 (đã tắt, đã xoá bản sao DB): đăng nhập Google giả → cookie HttpOnly/Secure/Lax; /vi «Có thể rút 0đ»; dán link → chọn mã FB → nút «Mua trên Shopee» có `sub_id` riêng; 👛 ví → nút «🏦 Tài khoản nhận tiền»; đã đăng nhập vào /dang-nhap → /vi; đăng xuất xoá cookie; Origin lạ → 403.
- Nạp 08:21Z: backup `data/backups/cashback-before-web-wallet-20261218T081958Z.sqlite` (integrity ok, 72 khách / 36 dòng ví / 2 lệnh rút khớp DB thật) + bản .env cũ `data/backups/env-before-web-wallet-*.bak`; thêm `WEB_CHANNEL_SECRET` (sinh ngẫu nhiên, không in), `WEB_WALLET_ENABLED=1`, `WEB_GOOGLE_CLIENT_ID=` (trống) vào .env và `storage/db/config/store-web.env` (600); cài + bật `cashback-web` (127.0.0.1:8093, health ok, thiếu khoá → 403, 3 bảng web_* đã tạo); restart cashback-zalo (log khởi động sạch); cài lại store-web.service (EnvironmentFile) + build + restart: /vi /dang-nhap /dang-nhap/zalo /kiem-tra 200, Google sai → 401, /bot chưa đăng nhập → 401. Site Python thật 200; 5 dịch vụ active.
- Gỡ nhanh: `WEB_WALLET_ENABLED=0` + restart cashback-web cashback-zalo (web báo «tạm đóng»), hoặc `systemctl disable --now cashback-web`.
- Còn: chủ bot gửi Google Client ID (điền vào .env + store-web.env, restart cashback-web + store-web) và /setdomain; giai đoạn 4 PLAN-234 chuyển tên miền.
- 18/12 08:51Z: chủ bot điền WEB_GOOGLE_CLIENT_ID (.env + store-web.env, khớp, đúng dạng); restart cashback-web, build + restart store-web: /dang-nhap có Client ID, token Google sai → 401. Nút Google chạy khi tên miền chuyển sang Next (chờ WAF).

## /kiem-tra báo giá món bất kỳ — DONE, nạp 18/12 09:06Z (chủ bot duyệt)
- `CashbackService.quote_link` (tách nguyên khối báo giá trong handle_text, không đổi hành vi; bot và web dùng chung).
- cashback-web `POST /quote` (khoá chung; cờ `WEB_QUOTE_ENABLED`): cùng nguồn (native nếu cấu hình, không thì AddLiveTag Product Data) + chính sách bot ở hạng thấp nhất; chỉ xem, không ghi sổ link. Mỗi IP `WEB_QUOTE_PER_IP_HOUR`=10 lượt/giờ, cả web `WEB_QUOTE_PER_DAY`=300/ngày (chỉ tính lượt gọi nguồn), mỗi món nhớ 30 phút, lỗi nhớ 5 phút. «Mua thẳng» an_redir `sub_id=WEBCHECK`.
- /kiem-tra: món ngoài danh sách đã quét (kể cả link rút gọn Shopee) → báo giá trực tiếp; hết lượt / lỗi → nút mở bot như cũ. Không gọi ChoCode (không có dòng «giá đã tốt chưa» cho món này). TikTok vẫn mở bot.
- Proof: `tests/test_cashback_web_channel.py` 12 passed (thêm: cùng nguồn + không ghi sổ link + nhớ 30 phút, giới hạn IP / ngày / tắt / link lạ / thiếu khoá, lỗi nguồn nhớ). Bot: test_cashback_bot / zalo / native_quote / plan177 / native_shopee_quote 222 passed. Thử trọn luồng (DB trống mới, chặn mạng, nguồn giả, tắt native): câu chia sẻ có link → «Áo Polo Nam 250.000đ, hoàn ≈12.000đ», nút bot w_9_8, mua thẳng WEBCHECK; lượt thứ 4 cùng IP (giới hạn thử 3) → «Web đang có nhiều lượt kiểm tra». Đã tắt, xoá.
- Nạp 09:06Z: sao lưu `storage/db/config/.env.before-quote-20261218T090624Z`; thêm `WEB_QUOTE_ENABLED=1`, `WEB_QUOTE_PER_IP_HOUR=10`, `WEB_QUOTE_PER_DAY=300`; restart cashback-web; build + restart store-web. Tên miền thật: link Baking Soda vẫn ra từ danh sách quét; món ngoài danh sách 90679120/50703217645 → «Nước ngâm kính áp tròng NixCare 69.000đ, hoàn ≈1.657đ», nút bot w_90679120_50703217645, mua thẳng WEBCHECK. Rollback: `WEB_QUOTE_ENABLED=0` + restart cashback-web (trang tự về nút bot).
- Chủ bot restart cashback-bot + cashback-zalo 09:10Z (cùng a2de1c90), cả hai active, log sạch.

## Báo admin link tạo trên web + làm lại màn /vi — DONE, nạp 18/12 09:35Z (chủ bot duyệt)
- Lỗi: kênh web trả câu trả lời bot thẳng về trang nhưng không `mark_delivered` / `notify_link_sent` như Telegram / Zalo → link web treo «pending», admin không có tin «Đã gửi link» (link #418 của chủ bot).
- Sửa: `/bot` của cashback-web ghi đã giao + báo admin sau mỗi thao tác (chỉ link có sub_id mới báo, một link một tin). Tin có dấu «🌐 Web»; khách Google hiện «Google #N» (trước bị nhãn «Zalo #N»).
- Màn /vi làm lại: đầu ví có nút Rút tiền / Xem đơn + 3 ô số + dòng tài khoản; khung hội thoại với bot (giữ 8 lượt, ô tự xoá sau khi gửi, dấu đang trả lời, nút chọn chỉ ở câu mới nhất); cột phải Đơn gần đây + 3 bước tiền hoàn. Không thêm câu hứa thời gian.
- Proof: tests/test_cashback_web_channel.py 13 passed (thêm test dán link → chọn mã → link «sent» + đúng 1 tin LINK_SENT có «🌐 Web», «Google #1»). 15 test cashback lỗi giống hệt HEAD (có sẵn). Bản thử Playwright 1280 / 390 không lỗi console. Nạp: backup `storage/db/cashback-before-web-notify-20261218T093505Z.sqlite`, restart cashback-web, bù link #418 (sent + tin admin gửi 09:35:20Z), build + restart store-web, CSS mới có trên tên miền thật.

## Báo admin khách mới vào qua web — DONE, nạp 18/12 09:40Z (chủ bot duyệt)
- Lỗi: đăng nhập Telegram trên web upsert khách nhưng bỏ tin «Người dùng mới»; khách Google chỉ được ghi sổ (và báo, nhãn sai «Zalo #N») khi gõ tin đầu tiên.
- Sửa: lần đầu vào qua web (Google / Telegram) → `notify_new_user(source="web")`, tin «🆕 Người dùng mới · 🌐 Web», khách Google «Google #N» (cả dòng chi tiết, cả tin «Đã gửi link»). Một khách một tin. Zalo «web» không đổi (khách Zalo đã có từ bot).
- Proof: test_cashback_web_channel 14 passed (thêm test 2 đường đăng nhập, 1 tin / khách, đúng nhãn); 15 test cashback lỗi giống hệt HEAD. Nạp: backup `storage/db/cashback-before-web-newuser-20261218T094051Z.sqlite`, restart cashback-web, bù khách Google #28 (đăng nhập 09:32Z) → tin NEW_USER.

## Tên Google trong tin admin — DONE, nạp 18/12 (chủ bot yêu cầu)
- Chủ bot muốn thấy tên khách Google để dễ hình dung. Lưu claim `name` của ID token vào `channel_identities.display_name` (như tên Zalo; gọn khoảng trắng, ≤80 ký tự; không email / ảnh), cập nhật mỗi lần đăng nhập. Tin admin: «Tên · Google #N». Ảnh đăng bài vẫn che tên (showcase.mask_name).
- Khách #28 đăng nhập trước bản này: chưa có tên, có khi đăng nhập lại.
- Proof: test_cashback_web_channel 14 passed; 15 test cashback lỗi giống hệt HEAD. Nạp: backup `storage/db/cashback-before-web-gname-20261218T094456Z.sqlite`, restart cashback-web.

## Tên Zalo trong mọi tin admin — nạp 18/12 (chủ bot yêu cầu)
- `AdminNotifier._who`: khách ID âm tra `channel_identities` → «Tên · Zalo #N» / «Tên · Google #N» (thoát HTML, ≤40 ký tự); chưa có tên giữ «Zalo #N». Áp cho tin người dùng mới, đã gửi link, hỗ trợ, khách bổ sung, đơn Shopee mới, rút tiền.
- Proof: test_cashback_web_channel 15 passed (thêm test tên Zalo / không tên / ký tự HTML); bộ cashback lỗi giống hệt HEAD (15 + test_csv_export_sent_as_document). Nạp: backup `storage/db/cashback-before-zalo-name-20261218T095312Z.sqlite`, restart cashback-web; chủ bot restart cashback-bot + cashback-zalo.
- Chưa làm (chờ chủ bot): màn thống kê admin (views._stats_who, insights) ghi khách Google là «Zalo · tên»; web_batch ghi khách Zalo «#-N».
