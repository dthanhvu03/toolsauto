# PLAN-265 — Gộp bảng điều khiển về MỘT giao diện (React), bỏ dần Classic (Jinja)

| | |
|---|---|
| Người giao | Chủ bot, trực tiếp 23/12: «gộp lại và tái cấu trúc đúng là 1 giao diện hoàn chỉnh, câu từ nghiệp vụ đúng, sắp xếp lại toàn bộ» |
| Executor | Claude Code (UX) — phần cần API JSON mới ghi rõ ở từng bước |
| Trạng thái | Bước 1 XONG trong code (chờ restart Web_Dashboard) · bước 2–5 chưa làm |

## Hiện trạng (rà 23/12)

Cùng một tool có 3 khung: React `/app` (`apps/admin`), Jinja «hang động» (`templates/layouts/app.html`), Jinja sáng
(`layouts/app_light.html`, 5 trang Cashback). Menu Classic trỏ về trang Classic nên người dùng rơi lại giao diện cũ.

## Menu thống nhất (bước 1, dùng cho cả 3 khung)

- Tổng quan
- **Nguồn & kho video**: Nguồn video · Kho video
- **Dựng video**: Dự án dựng · Phim tài liệu từ audio · Lấy video từ TikTok · Nguyên liệu dựng · Kênh & mẫu dựng
- **Đăng bài**: Lịch đăng · Kênh & key Buffer
- **Nội dung & AI**: Prompt AI · Từ khoá cấm
- **Khách & doanh thu**: Threads kéo khách · Khách các bot · Tiền hai bot · Hoàn tiền Cashbot
- **Hệ thống**: Nhật ký · Cài đặt · Panel hệ thống · Loại dữ liệu · Cơ sở dữ liệu · Tin báo Telegram

Tên giữ nguyên vì đang được nhắc ở tin Telegram / tài liệu: Panel hệ thống, Tiền hai bot, Khách các bot, Threads kéo khách.

## Bước 1 — một menu, một tên gọi (XONG)

- `apps/admin/src/app/nav.ts`, `templates/layouts/app.html`, `app_light.html`: cùng nhóm, cùng tên, mọi mục trỏ trang React.
- Tên trang khớp tên menu (Kho video, Prompt AI, Cơ sở dữ liệu, Dự án dựng, Phim tài liệu từ audio, Kênh & key Buffer…).
- Trang Cài đặt: hết chữ tiếng Anh. Nút «Classic» → «Giao diện cũ». Tên tool thống nhất «ToolsAuto».
- Chưa gỡ trang Classic nào: nút «Giao diện cũ» ở từng trang vẫn mở được để làm việc React chưa có.

## Bước 2 — bù phần chỉ thiếu giao diện (API đã sẵn)

- Nguồn video: hiện ngưỡng view / số video / lỗi lần quét; thêm nguồn không gắn kênh; CẢNH BÁO: đổi kênh ở React đang
  ghi đè danh sách nhiều kênh thành một kênh.
- Kho video: lọc theo view tối thiểu, thêm trạng thái (DRAFTED, DUPLICATE, REUP, BOOST_PENDING) và nền tảng, ô đếm theo
  trạng thái, ảnh thu nhỏ + nút tải file reup.
- Nhật ký: lọc theo job và theo nguồn sự kiện.
- Cơ sở dữ liệu: tìm dòng, số dòng, tổng số, xuất CSV, xoá dòng, bảng kết quả SQL.
- Từ khoá cấm: sửa từ khoá, nhóm, nhập / xuất CSV, danh sách cho phép, kết quả thử dễ đọc (API đều JSON sẵn).
- Cài đặt: ô chọn cho giá trị dạng danh sách, hiện mặc định + khoảng cho phép, báo lỗi từng dòng, cho sửa giá trị từ .env.
- Prompt AI: nút chèn biến, mở thẳng một prompt bằng `?key=`.

## Bước 3 — cần API JSON mới (hàm xử lý đã có)

- Kho video: caption AI (viết / viết lại, chép), lý do lỗi, cắt lại (khung hình, điểm cắt), chia phần, reup lại theo
  mẫu, tải bản gốc.
- Nguồn video: sửa ngưỡng từng nguồn, quét tất cả.
- Nhật ký: loại sự kiện (hoạt động / kỹ thuật), chi tiết sự kiện.
- Lịch đăng: chi tiết job.
- Cài đặt: đưa về mặc định. Prompt AI: chạy thử.
- Panel hệ thống: 9Router (trạng thái, cấu hình, thử), cookie Gemini, ảnh chụp bot, thông tin / dọn / vacuum DB, dung
  lượng thư mục, trạng thái worker.
- Hoàn tiền Cashbot: 5 trang chỉ đọc (tổng quan, danh sách khách, một khách, tìm mã, một link) → trang React.
- Sức khoẻ hệ thống (`/health`): đưa số liệu vào Panel hệ thống; GIỮ `GET /health` cho `ta.sh` và extension.

## Bước 4 — chủ bot quyết

- Bỏ các nút job Facebook cũ (duyệt nháp, chạy ngay, đổi style)? Worker FB đã gỡ khỏi pm2.
- Bỏ tab sự cố / báo cáo AI ở Nhật ký? Không còn nơi nào ghi sự cố mới.
- Cho huỷ / dời lịch Buffer trên web (tốn lượt gọi Buffer)? Hiện chỉ làm qua Telegram.
- Giữ nút «Quét ngay» (quét danh sách đối thủ TikTok gắn theo tài khoản, khác Nguồn video)?
- Các lệnh mạnh ở Panel (kéo Git, dừng / khởi động toàn bộ, kill Chrome, VNC) có đưa sang React không?

## Bước 5 — gỡ Classic

Từng trang đủ chức năng thì: đường cũ chuyển hướng sang trang React (trang React phải đọc `?q=`, `?job_id=`), bỏ nút
«Giao diện cũ», xoá template + test gắn với HTML cũ. Giữ: `/login`, `GET /health`, `/health/gemini/cookie-sync`,
`/app/logs/tail`, `/viral/{id}/phone|reup-preview|reup-thumb|frame/{idx}`, router `/compliance/*` (React đang gọi).
Sửa câu Telegram còn nhắc nút «Tải file» / «Sao chép» của Classic (`core/notifier/formatting.py`).

## Proof bước 1

- `npm run build` (apps/admin) sạch. Test dựng trang / menu: xem current-status.


---

## Đổi hướng 23/12 (chủ bot): dựng trang web mới, không vá khung cũ

Chủ bot: «tái cấu trúc làm mới hết UI UX, không phải sửa cái khung có sẵn, bỏ cái đó làm lại một trang web mới».
Từ đây các bước 2–5 ở trên (chuyển từng trang Jinja sang khung React `apps/admin`) **không làm nữa**.
Bước 1 (một menu, đổi tên) giữ nguyên cho bản cũ trong lúc chờ.

### Trang mới: `apps/console/` → `/console`

- Vite + React 18 + TypeScript + Tailwind 3, **Ark UI** (ô chọn, hộp hỏi lại, tờ trượt menu, phân trang, công tắc, tin báo), TanStack Query, react-router. Không dùng lại file nào của `apps/admin` hay Jinja.
- Bảng màu Mộc lấy từ web khách (`apps/web/app/globals.css`): xanh lá chủ đạo, navy / xanh dương; chữ Manrope có dấu tiếng Việt.
- Build ra `apps/toolsauto/static/console/` (commit vào git như `static/admin`); FastAPI phục vụ ở `/console` và `/console/*` (`platform/dashboard_shell/router.py`), sau cùng lớp đăng nhập với `/app`.
- Chỉ gọi API JSON sẵn có (`/api/admin/*`); không thêm, không sửa API.
- Bộ lọc và số trang nằm trên thanh địa chỉ (`?loc=…&tim=…&trang=…`).

### Đợt 1 (xong 23/12)

| Màn | Đường dẫn | Làm được |
|---|---|---|
| Tổng quan | `/console` | việc cần để mắt, 4 con số, bảng từng kênh, bài lỗi gần đây |
| Nguồn video | `/console/nguon-video` | thêm, đổi kênh đăng, bật / tắt, quét ngay, xoá (có hỏi lại) |
| Kho video | `/console/kho-video` | lọc trạng thái, tìm, thêm link lẻ, xử lý, đánh dấu đã đăng, xoá |
| Lịch đăng | `/console/lich-dang` | đang chờ / đã đăng / lỗi, tìm (chỉ xem, như bản cũ) |
| Nhật ký | `/console/nhat-ky` | lọc mức, tìm |

17 màn còn lại (sau đợt 2 còn 15) có mặt trong menu (chấm nhỏ bên phải) và mở ra thẻ «chưa dựng lại ở trang mới» kèm nút sang bản cũ.

Proof: `npm run build` sạch; `tests/test_console_page.py` 3 qua; chụp Chromium 1440px và 390px trên 6 màn với dữ liệu thật: 0 lỗi console, 0 tràn ngang; bấm thử ô chọn kênh, hộp hỏi xoá, lọc, phân trang (không gửi lệnh ghi nào).
Chưa thử: các nút ghi dữ liệu (thêm nguồn, quét, xử lý, xoá…) trên máy chủ thật; chưa mở sau lớp đăng nhập thật (cần `pm2 restart Web_Dashboard`).

### Đợt 2 (xong 23/12)

| Màn | Đường dẫn | Làm được |
|---|---|---|
| Kênh & key Buffer | `/console/kenh-buffer` | tình trạng từng key (lỗi, lượt gọi còn lại), đổi tên, thêm / thay key, hỏi Buffer ngay, giờ đăng + ngôn ngữ caption từng kênh |
| Cài đặt | `/console/cai-dat` | 178 thông số theo 20 nhóm, tìm xuyên nhóm, sửa nhiều ô rồi lưu một lần, dùng lại mặc định, nhập secret mới, thử kết nối |

Proof: build sạch; chụp 1440px và 390px với dữ liệu thật, 0 tràn ngang; thử sửa 2 ô → thanh «2 thay đổi chưa lưu» → bỏ thay đổi → tìm «hashtag». Bản xem thử chặn mọi lệnh ghi nên **chưa có lần lưu thật nào** (lưu cài đặt, lưu giờ kênh, thêm key, đổi tên).
So với bản cũ, Cài đặt mới chưa có: cảnh báo mềm `warnAbove` / `warnBelow`, kiểm cặp min–max trước khi gửi (máy chủ vẫn kiểm).

### Đợt 3 (xong 23/12)

| Màn | Đường dẫn | Làm được |
|---|---|---|
| Khách các bot | `/console/khach-bot` | số khách từng bot, khách tới từ đâu, danh sách khách (lọc bot, tìm, phân trang) |
| Threads kéo khách | `/console/threads` | bật / tắt, đăng nhập lại, hạn mức, từng tài khoản (cho chạy / tạm nghỉ), duyệt / sửa / bỏ / AI viết lại câu trả lời, bài tự đăng, bình luận lại |

Proof: build sạch; Khách các bot chụp với dữ liệu thật; Threads chụp với **dữ liệu mẫu** (API Threads dựng phiên trình duyệt nên không gọi trong bản xem thử). 0 lỗi console, 0 tràn ngang ở 1440px và 390px. Chưa có lần bấm ghi thật nào.

### «Tiền hai bot»: KHÔNG bê nguyên (chủ bot 23/12)

Chủ bot: «tách ra, từng phần; Tiền hai bot anh thấy sai sai logic và nghiệp vụ».
→ Không dựng lại trang 10 tab cũ. Tách thành các màn riêng theo nghiệp vụ, mỗi màn soát lại logic với chủ bot trước khi dựng.
Đề xuất tách (chờ chủ bot chốt và nói rõ chỗ đang sai):

| Bot | Màn | Lấy từ tab cũ |
|---|---|---|
| Cashbot | Doanh thu hoa hồng | Tổng quan (phần Cashbot) |
| Cashbot | Duyệt hoa hồng | Duyệt hoa hồng |
| Cashbot | Ví khách & rút tiền | Ví khách, Rút tiền |
| Cashbot | Đối soát kỳ Shopee trả | Kỳ thanh toán |
| Cashbot | Tỉ lệ chia hoa hồng | Tỉ lệ hoa hồng |
| Cashbot | Nhắc khách & deal | Nhắc & deal |
| AI Store | Doanh thu & lãi | Tổng quan (phần Store), AI Store |
| AI Store | Giá bán & hàng | AI Store → giá |
| AI Store | Nạp ví & chỉnh ví | AI Store → tiền |
| Chung | Hỗ trợ khách | Hỗ trợ |
| Chung | Sổ tiền ra vào | Giao dịch ra vào |

«Hoàn tiền Cashbot» (5 trang Jinja `/cashback`) chỉ có HTML, chưa có API JSON → cần backend, gộp vào nhóm Cashbot ở trên khi làm.

### Đợt 4a (xong 23/12): Doanh thu hoa hồng Cashbot

`/console/cashbot-doanh-thu`, dùng `GET /bots/api/summary` (không đổi backend). Thay 8 ô số rời của tab «Tổng quan» cũ bằng:
- 4 ô đầu: hoa hồng sàn tính (so kỳ trước), phần giữ lại, đơn thành công, giá trị khách mua.
- Bảng tính «Hoa hồng đi đâu»: hoa hồng (đã trả / còn chờ sàn) − chia khách − để dành phí thuế = phần giữ lại − chi phí vận hành = lãi / lỗ.
- Thẻ riêng «Tiền hoàn của khách, tính tới lúc này» (không theo kỳ), kèm dòng quỹ được phép chi có đủ trả khách không (= `fund.allocatable − owed.paid − owed.reserved`, cùng công thức `FundPosition` ở `cashback/payouts.py`).
- Cột hoa hồng theo ngày đặt đơn, có bảng số.

Proof: build sạch; chụp 1440px và 390px với số thật (30 ngày: 340.325đ hoa hồng, giữ 91.587đ), 0 lỗi console, 0 tràn ngang; rê cột, mở bảng, đổi kỳ chạy.
Dữ kiện đã báo chủ bot (chưa sửa, thuộc backend): `cancelled_commission` luôn 0; chi phí vận hành 1.000.000đ/tháng lớn hơn phần giữ lại mọi kỳ; «đã đối soát» chỉ là phần sàn đã trả trong số hoa hồng của kỳ.
Mục «Tiền hai bot (bản cũ)» còn trong menu cho các phần chưa tách.

### Đợt 4b (xong 23/12): Ví khách & rút tiền (Cashbot)

`/console/cashbot-vi`, hai phần chọn ở đầu trang (`?xem=vi`):
- **Yêu cầu rút**: yêu cầu đang chờ (điều kiện đạt / chưa đạt, mã QR + chép số tài khoản / số tiền / nội dung, mã giao dịch, xác nhận tên), chọn nhiều → một lô «đã chuyển» hoặc «từ chối» gửi duyệt qua Telegram (`POST /bots/api/batches`, cùng khoá an toàn như bản cũ), theo dõi lô 3 giây một lần, các lô gần đây, lịch sử rút lọc theo tình trạng.
- **Ví từng khách**: 4 tổng, sắp xếp, tìm, bấm một khách mở tờ trượt (tiền hoàn từng đơn, các lần rút, diễn biến).

Proof: build sạch; ví và lịch sử rút chụp với số thật; phần yêu cầu chờ + lô dùng **dữ liệu mẫu** (hiện không có yêu cầu nào đang mở, và `payouts/open` dựng `TrackingRepository` nên không gọi trong bản xem thử). Lượt thử gửi lô ra đúng thân `{"kind":"pay","items":[{id,version,ref,verify}]}`. 0 lỗi console, 0 tràn ngang ở 1440px và 390px.
Chưa thử: một lô thật đi hết vòng web → Telegram → ghi sổ.

### Đợt 4c (xong 23/12): Hoa hồng từng đơn (tab «Duyệt hoa hồng» cũ)

`/console/cashbot-don`. Đổi tên vì tab cũ không duyệt gì: nút chỉ ghi «đã xem cảnh báo», không đổi hoa hồng hay ví.
- 6 nhóm đặt tên theo việc và gọi «sàn» chung (đơn có cả Shopee lẫn TikTok): Cần anh xem / Chờ sàn duyệt / Đã xem, chờ sàn / Hoa hồng bị đổi / Sàn đã trả / Bị từ chối, huỷ.
- Mỗi đơn: sàn báo (kèm số ban đầu nếu bị đổi), khách nhận, anh giữ, tình trạng + lý do. Tick nhiều đơn → «Đánh dấu đã xem» (`POST /bots/api/commissions/review`). Bấm đơn mở tờ chi tiết + lịch sử sàn đổi.
- Sửa ở tầng hiển thị: nhãn máy chủ ghi «Shopee» cho đơn TikTok → đổi thành «TikTok»; mã thô (PENDING, NEEDS_REVIEW…) trong lịch sử → chữ.

Proof: build sạch; chụp với dữ liệu thật (2 đơn cần xem / 38 đơn), 0 lỗi console, 0 tràn ngang ở 1440px và 390px; tick, mở tờ chi tiết, đổi nhóm chạy; không có lệnh ghi nào được gửi. Chưa bấm «đã xem» thật.
Dữ kiện backend đã báo chủ bot (chưa sửa): `LIST_LABELS` / `validation_label` ghi cứng «Shopee» cho cả đơn TikTok; có đơn TikTok nằm nhóm «đã trả» (`settled=true`) nhưng lý do vẫn «chưa có nguồn đối soát tiền thật».

### Đợt 4d (xong 23/12): Đối soát tiền sàn trả (tab «Kỳ thanh toán» cũ)

`/console/cashbot-doi-soat`. Gọi mỗi dòng là một **đợt** sàn chuyển (bản cũ gọi «kỳ» nhưng một tháng có nhiều dòng cùng tên «2026-12»), ghi rõ sàn (Shopee / TikTok theo mã thanh toán).
- 4 ô: chờ anh xác nhận tiền về, đã về và khớp, trong đó của khách, trong đó phần anh.
- Thẻ «Việc cần làm»: chỉ các đợt có `confirm_amount`, tick «Tiền đã về tài khoản, đúng X» → một lô gửi duyệt qua Telegram (`POST /bots/api/settlement/batch`). Khoản điều chỉnh mở cũng tick ở đây.
- Danh sách mọi đợt (hoa hồng − phí thuế → sàn chuyển → về tài khoản → của khách / phần anh); bấm mở tờ chi tiết: số sàn báo, chia theo loại đơn, chỗ chưa khớp, «So lại sổ với chứng từ», chứng từ + «Đã xem», đơn trong đợt.
- Nhật ký đối soát.
- `BatchCard` gom về `ui/BatchCard.tsx`, dùng chung với màn Ví khách & rút tiền.

Proof: build sạch; danh sách đợt chụp với số thật (12 đợt: 10 khớp = 444.656đ về tài khoản, 2 đợt chờ = 21.408đ); tờ chi tiết + lô duyệt dùng **dữ liệu mẫu**. Lượt gửi thử ra đúng thân `{"changes":[{"type":"bank","batch_id","amount"}]}`. 0 lỗi console, 0 tràn ngang ở 1440px và 390px. Chưa có lô đối soát thật nào đi qua màn mới.

### Đợt 4e (xong 23/12): Tỉ lệ chia hoa hồng (tab «Tỷ lệ hoàn» cũ)

`/console/cashbot-ti-le`. Một màn cho mọi mức chia: tỉ lệ chia chung (trần 70%), % từng hạng, để dành phí sàn / thuế, điều kiện lên hạng, lịch đã hẹn, các lần đã đổi.
- Thẻ đầu «100.000đ hoa hồng đi đâu»: trừ phí, trừ thuế, khách nhận, anh giữ (số khách nhận lấy từ `POST /bots/api/policy/preview`, cùng công thức bot báo giá).
- Gõ số là bảng «trước và sau khi đổi» tính lại (đơn mẫu + 200 link gần nhất), hạng nào vượt trần chung thì gắn nhãn.
- Mọi thay đổi gom vào một lô `POST /bots/api/policy/batch`, anh bấm duyệt trên Telegram thì bot mới đổi. Chọn «ngay khi duyệt» hoặc «từ 0 giờ ngày mai» cho tỉ lệ chung và mức để dành.
- Kiểm ở client trước khi gửi (số nguyên 0–70, thứ tự hạng, Vàng ≥ Bạc, khoảng điều kiện); máy chủ vẫn kiểm lại.

Proof: build sạch; `tests/test_console_page.py` 3 qua; chụp với số thật (chia chung 70%, Đồng 60 / Bạc 65 / Vàng 70, phí 0,98%, thuế 10%); bảng xem trước tính bằng hàm thật `policy_preview`. Lượt gửi dùng **lô mẫu**, thân gửi `{"changes":[{"type":"share","bps":6500,"when":"tomorrow"},{"type":"tier","tier":"BRONZE","bps":5500}]}`. 0 lỗi console, 0 tràn ngang ở 1440px và 390px. Chưa có lô đổi mức thật nào đi qua màn mới.

Dữ kiện backend (chưa sửa): `policy().ranks[].per_100k` không trừ phí / thuế (60.000đ) trong khi bot báo khách 53.412đ, màn mới không dùng số này; `members` của hạng Đồng luôn 0 vì khách Đồng không có dòng trong `member_ranks`.

### Đợt 4f (xong 24/12): Nhắc khách & deal (tab «Chăm khách» cũ, phần Cashbot chủ động nhắn)

`/console/cashbot-nhac-khach`, bốn phần trên URL `?xem=`:
- **Nhắc mùa sale**: công tắc, các lượt sắp tới kèm nội dung khách nhận; duyệt / bỏ qua / đưa về chờ duyệt (`POST /bots/api/engage/sale/{id}`).
- **Tin tự động**: nhắc link chưa dùng, báo món giảm giá, theo dõi giá, báo mã giảm giá (+ gửi khách / chế độ thử), mỗi công tắc kèm số 7 ngày.
- **Deal hời**: 4 công tắc, món đang hời lọc theo danh mục (`?nhom=`), bỏ món / lấy lại.
- **Tin giới thiệu**: nội dung từng tin, đã gửi / chưa nhận (Telegram, Zalo), gửi cho khách chưa nhận sau một hộp hỏi lại.
- Thêm `ui/Toggle.tsx` (Ark Switch); `Confirm` nhận thêm `cancel`, `tone`.

Không đụng tiền nên làm thẳng trên web như bản cũ, không qua lô Telegram.

Proof: build sạch; số thật đọc từ bản sao DB (40 khách nhận nhắc sale, 28 lâu không dùng, 5 lượt chờ duyệt, 3 khách đăng ký deal, 42 món hời, 6 tin giới thiệu còn 87 lượt chưa gửi). Các lệnh ghi thử bằng **mock**, đúng đường và thân: `engage/announce/deals-v1 {}`, `engage/sale/2026-12-25:eve {"action":"approve"}`, `engage/deals/{id} {"on":false}`, `engage/switch/deals {"on":false}`. 0 lỗi console, 0 tràn ngang ở 1440px và 390px. Chưa bấm lệnh ghi thật nào.

### Đợt 4g (xong 24/12): Doanh thu & lãi AI Store

`/console/store-doanh-thu`, kỳ trên URL `?ky=` (7 ngày / 30 ngày / tháng này / từ đầu), đọc `GET /bots/api/summary` (phần `store`) và `GET /bots/api/store` (đơn). Màn chỉ đọc, không có lệnh ghi.
- 4 ô: doanh thu đơn đã giao, giá vốn, lãi sau giá vốn (kèm biên lãi), lãi sau cả chi phí khác; có số kỳ liền trước.
- Thẻ «Lãi kỳ này tính thế nào» và thẻ «Tiền khách nạp và tiền đang giữ hộ» (tách hẳn tiền nạp ví khỏi doanh thu).
- Bảng từng ngày / tuần / tháng; món lãi nhất; khách lẻ và cộng tác viên; vốn đã nạp ở FatCat; đơn anh tự mua tách riêng.
- Đơn gần đây (100 đơn), lọc trạng thái `?loc=`, phân trang `?trang=`.

Proof: build sạch; số thật 30 ngày: doanh thu 1.435.730đ / 48 đơn, giá vốn 1.275.512đ, lãi 160.218đ (biên 11,2%), khách nạp 1.505.430đ, số dư ví khách 132.400đ. 0 lỗi console, 0 tràn ngang ở 1440px và 390px; lọc và phân trang đổi URL đúng.

Dữ kiện: đơn #80 trạng thái `failed` nhưng `refunded = 0` (đơn anh tự đặt, chưa thu tiền); màn mới ghi «chưa thu tiền», không ghi «đã hoàn».

### Đợt 4h (xong 24/12): Giá bán & hàng của AI Store

`/console/store-gia-ban`, lọc trên URL (`?loc=`, `?tim=`, `?trang=`).
- 4 ô: đang bán còn hàng, đang bán nhưng nguồn hết hàng, tạm ngưng, mức tăng chung FatCat.
- Thẻ «Mức tăng giá chung cho hàng FatCat»: chọn mức có sẵn hoặc tự nhập (% / số tiền) → xem trước từng món đổi giá và lãi ước tính (`POST /bots/api/store/markup/preview`) → hộp hỏi lại → `POST /bots/api/store/markup {product_id:null, code}`.
- Danh sách món: giá vốn, giá bán, lãi mỗi món, công tắc bán (`POST /store/products/{id}/active`), tờ «Mức riêng» cho món FatCat còn hàng.
- Không đụng ví khách nên làm thẳng trên web như bản cũ.

Proof: build sạch; số thật: 93 món (53 đang bán còn hàng, 22 nguồn hết hàng, 18 tạm ngưng), mức chung +5%, 35 món FatCat. Xem trước +15% bằng hàm thật: 13 món đổi giá. Lệnh ghi thử bằng **mock**, đúng thân: `store/markup {"product_id":null,"code":"p1500"}`, `store/markup {"product_id":24,"code":"p750"}`, `store/products/59/active {"active":false}`. 0 lỗi console, 0 tràn ngang ở 1440px và 390px. Chưa bấm lệnh ghi thật nào.

Dữ kiện backend (chưa sửa): `GET /store/products` chỉ trả `base` / `own` / `sold` cho món FatCat còn hàng; 58 món nguồn khác không có mức tăng hay số bán trên API web, nên màn mới chưa chỉnh mức riêng cho các món đó. Mức chung trên web chỉ áp cho nguồn FatCat.

### Đợt 4i (xong 24/12): Nạp ví & chỉnh ví của AI Store

`/console/store-nap-vi`. Việc đổi số dư ví gom thành một lô (`POST /bots/api/store/batch`), chủ bot bấm duyệt trên Telegram của AI Store thì bot mới làm; web theo dõi `GET /store/batch/{id}`.
- 4 ô: mã nạp đang chờ, khách nạp hôm nay, 7 ngày, số dư ví mọi khách.
- «Mã nạp đang chờ tiền về»: mỗi mã chọn Để yên / Tiền đã về, cộng ví / Huỷ mã.
- «Cộng hoặc trừ ví một khách»: tìm khách (`GET /store/customer?q=`), cộng / trừ, số tiền, lý do; kiểm trước ở client (1đ–10 triệu, không trừ quá số dư, lý do ≥ 3 ký tự).
- Các lô gần đây; «Mã nạp gần đây» (100 mã, lọc `?loc=`, phân trang).

Proof: build sạch; số thật: 0 mã đang chờ, nạp hôm nay 64.000đ, 7 ngày 358.830đ, số dư ví khách 132.400đ, 100 mã gần đây (69 đã cộng, 31 đã huỷ). Mã đang chờ, khách tìm được và lô duyệt dùng **dữ liệu mẫu**; thân gửi `{"changes":[{"type":"topup","id":109},{"type":"topup_cancel","id":110},{"type":"adjust","user_id":111,"delta":50000,"note":"bù đơn lỗi"}]}`. 0 lỗi console, 0 tràn ngang ở 1440px và 390px. Chưa có lô thật nào đi qua màn mới.

### Đợt 4j (xong 24/12): Hỗ trợ khách (ticket Cashbot)

`/console/ho-tro-khach`, nhóm trên URL `?nhom=` (mới / đang xử lý / chờ khách / chờ sàn / đã kết luận), đọc `GET /bots/api/support?group=`.
- Danh sách yêu cầu; bấm mở tờ chi tiết (`GET /support/{id}`): lời khách, dữ liệu của khách trong bot, diễn biến.
- Trả lời khách (`POST /support/{id}/reply {text}`) và chuyển trạng thái (`POST /support/{id}/status {status, note}`); lý do bắt buộc với trạng thái `needs_reason`; ghi rõ trạng thái nào bot báo cho khách.
- Không đụng tiền nên làm thẳng trên web như bản cũ. Chỉ có ticket của Cashbot (API không có phần AI Store).

Proof: build sạch; dữ liệu thật: cả 5 nhóm đều 0 yêu cầu (màn hiện trạng thái trống). Danh sách, tờ chi tiết, trả lời, chuyển trạng thái thử bằng **dữ liệu mẫu + mock**; thân gửi `support/7/reply {"text":…}`, `support/7/status {"status":"RESOLVED","note":…}`. 0 lỗi console, 0 tràn ngang ở 1440px và 390px.

### Đợt 4k (xong 24/12): Sổ tiền ra vào (tab «Giao dịch» cũ) — hết bảng tách «Tiền hai bot»

`/console/so-tien`, bộ lọc trên URL (`?ngay=`, `?bot=`, `?chieu=`, `?trang=`), đọc `GET /bots/api/transactions` (phân trang ở máy chủ, 50 dòng). Màn chỉ đọc.
- 4 ô: tiền vào, tiền ra, vào trừ ra (ghi rõ không phải lãi), số lần.
- Danh sách từng lần: sàn chuyển hoa hồng, khách nạp ví, chuyển tiền khách rút, nạp vốn nguồn hàng, chi phí; nhãn bot; khoản sàn mới báo có nhãn «chưa xác nhận về tài khoản».
- Viết lại chữ máy chủ ở tầng hiển thị: «Shopee trả kỳ 2026-12» → «Shopee chuyển hoa hồng tháng 12/2026», «Kỳ #9 · MATCHED» → «Đợt #9 · đã khớp».

Proof: build sạch; số thật 30 ngày: vào 1.891.628đ, ra 1.444.736đ, 86 lần; từ đầu: vào 3.110.348đ, ra 2.597.102đ, 124 lần. Lọc bot / chiều / kỳ và chuyển trang đổi URL đúng; không có lệnh ghi nào được gửi. 0 lỗi console, 0 tràn ngang ở 1440px và 390px.

Dữ kiện backend (chưa sửa): tổng «tiền vào» cộng cả khoản sàn mới báo, chưa xác nhận về tài khoản (hiện có đợt #12, 6.965đ).

Sau đợt này mọi tab của trang «Tiền hai bot» cũ đã có màn riêng ở trang mới; mục «Tiền hai bot (bản cũ)» đã bỏ khỏi menu trang mới 24/12 theo lời chủ bot; trang cũ vẫn mở được ở `/app/go/bots-finance`, `/console/tien-bot` giờ về trang Tổng quan.

### Đợt 5a (xong 24/12): Prompt AI (thay trang AI Studio cũ)

`/console/prompt-ai`, mục đang mở trên URL `?muc=`. Không thêm gì ở máy chủ: đọc `GET /api/admin/ai-studio`, lưu `POST /api/admin/ai-studio/save {key, value}`, chạy thử gọi đường cũ `POST /app/ai-studio/test-run` (form) rồi đọc chữ từ mẩu HTML trả về.
- 11 lời dặn chia ba nhóm: giọng viết theo ngách (6), quy tắc chung và dự phòng (4), riêng từng nền tảng (1). Tên gọi lại bằng tiếng Việt theo việc nó làm, kèm một dòng giải thích.
- Đổi mục không mất chữ đang gõ; mục chưa lưu có nhãn; nhắc giữ nguyên `{biến}`.
- «Chạy thử»: gọi AI thật một lần với bản đã lưu.

Proof: build sạch; 11 lời dặn đọc từ dữ liệu thật; lưu và chạy thử dùng **mock** (thân lưu `{"key":"ai.prompt.general","value":…}`, thân thử `prompt_content=…&niche=general`). 0 lỗi console, 0 tràn ngang ở 1440px và 390px. Chưa lưu thật, chưa gọi AI thật.

Lưu ý: phần «Chạy thử» phụ thuộc khuôn HTML của `templates/partials/test_run_*.html`; gỡ trang cũ thì cần một đường JSON thay thế (backend).

### Đợt 5b (xong 24/12): Từ khoá cấm (thay trang Compliance cũ)

`/console/tu-khoa-cam`, bốn phần trên URL `?xem=`. Không thêm gì ở máy chủ: dùng nguyên API `/compliance/*`.
- **Từ khoá cấm**: thêm (từ, nhóm, cách xử lý), lọc nhóm `?nhom=`, tìm `?tim=`, đổi cách xử lý (`PUT /keywords/{id}`), bật / tắt (`PATCH …/toggle`), xoá sau hộp hỏi lại (từ `fb_policy` không có nút xoá vì máy chủ từ chối), nhập CSV, tải file mẫu / cả danh sách, nhờ AI gợi ý.
- **Cụm từ được bỏ qua**: thêm, xoá (`/allowlist`).
- **Thử một đoạn văn**: `POST /test-check`, chỉ kiểm, không lưu, không gọi AI.
- **Bài đã bị bắt**: `GET /violations` theo 7 / 30 / 90 ngày, phân trang, tờ chi tiết (từ bị bắt, bài gốc, bài AI viết lại), tải CSV.
- Hai mức `VIOLATION` / `WARNING` gọi theo việc xảy ra: «Chặn, không đăng» / «Cho AI viết lại» (theo `check_and_rewrite`). Nhóm gọi lại bằng tiếng Việt.

Proof: build sạch; dữ liệu thật: 15 từ đang bắt (đều nguồn `fb_policy`, 5 nhóm), 5 cụm bỏ qua, 0 lần bắt trong 30 ngày. Lệnh ghi và «bài đã bị bắt» thử bằng **mock / dữ liệu mẫu**; thân gửi `POST keywords {"keyword","category":"custom","severity":"VIOLATION"}`, `PATCH keywords/14/toggle`, `POST test-check {"content"}`. 0 lỗi console, 0 tràn ngang ở 1440px và 390px. Chưa bấm lệnh ghi thật, chưa gọi AI thật, chưa thử nhập file CSV.

### Đợt 5c — màn «Lệnh bot Telegram» (24/12)

- `/console/lenh-telegram` (`pages/TelegramGuide.tsx`), thay trang cũ «Cấu trúc Telegram» (`/app/go/telegram`). Mục menu đổi tên từ «Tin báo Telegram» sang «Lệnh bot Telegram» cho đúng nội dung; `/console/tin-bao` tự chuyển sang địa chỉ mới.
- Màn chỉ để tra, không gọi API: 22 lệnh chia 5 nhóm, có ô tìm và nút chép; hai thẻ giải thích nút trong tin `/sansang` và `/han`.
- Trang cũ chỉ liệt kê 13 lệnh; bản mới chép đủ 22 lệnh từ `TelegramCommandHandler.MENU` (thêm `/hen`, `/keokhach`, `/tainguyen`, `/donrac`, `/jobs`, `/drafts`, `/retry`, `/viral`, `/discovery`). Bỏ ví dụ dùng kênh «Mê Câu Cá» (kênh đã bỏ).
- Proof: `tests/test_console_page.py` 4 passed (bài mới `test_telegram_guide_lists_every_bot_command` canh danh sách trên web khớp `MENU`); build sạch; Playwright 1440px / 390px: 0 lỗi console, 0 tràn ngang, tìm «ổ đĩa» ra `/tainguyen`, `/donrac`.
- Dữ kiện: danh sách trên web là bản chép tay (máy chủ chưa có API trả `MENU`); nút trong hai thẻ dưới chép từ trang cũ, đã dò thấy trong code bot trừ «Đăng ngay», «Đăng lại», «Chi tiết» (chưa dò ra chuỗi nguyên văn).

### Đợt 5d — màn «Máy chủ» (24/12)

- `/console/may-chu` (`pages/Machine.tsx`), thay «Panel hệ thống» (`/app/go/syspanel`). Dùng lại API JSON sẵn có: `GET /api/admin/processes`, `/processes/windows`, `/syspanel`; `POST /processes/{name}/{action}`, `/syspanel/retry-failed`, `/cancel-stuck`, `/worker/{pause|resume|safe-mode}`. Không sửa backend.
- Đầu trang: dòng «cần chú ý» + 6 ô (RAM / CPU Windows, ổ đầy nhất, RAM / CPU WSL, card đồ hoạ). Ba phần theo `?xem=`: Tiến trình (PM2 bật / tắt / khởi động lại; hai bot systemd chỉ xem, kèm lệnh restart và nút chép), Máy Windows, Hàng chờ đăng bài.
- Đổi so với bản cũ: tắt / khởi động lại hỏi bằng hộp thoại của trang (ghi rõ «tắt thì sao»); 5 nút xử lý hàng chờ đều hỏi lại, «Chạy lại bài lỗi» ghi số bài lỗi đang có; trạng thái bài hiện chữ nghiệp vụ thay cho mã tiếng Anh; phần đang xem nằm trên URL.
- Proof: build sạch; Playwright 1440px / 390px cả 3 phần: 0 lỗi console, 0 tràn ngang, 0 lệnh ghi gửi đi (chỉ mở hộp hỏi lại rồi bấm «Thôi»). Chưa bấm lệnh ghi thật nào.
- Dữ kiện (24/12): RAM Windows còn dưới 1 GB / 7,8 GB; ổ C: còn 19,2 GB (7%), ổ E: còn 13,9 GB (7%); hàng chờ luồng cũ có 4.575 bài «Đăng lỗi», 813 «Đã đăng», 1 «Đã huỷ». API chưa trả trạng thái tạm dừng / chế độ chạy thử của tiến trình đăng bài nên trang không hiện được đang bật hay tắt. Cookie Gemini, chỉnh 9Router, dọn DB / video, VNC, git pull chỉ có ở trang HTML cũ `/syspanel` (chưa có API JSON).

### Đợt 5e — màn «Cơ sở dữ liệu» (24/12)

- `/console/co-so-du-lieu` (`pages/DatabaseBrowser.tsx`), thay `/app/go/database`. Dùng lại API sẵn có: `GET /api/admin/database`, `/database/tables/{name}?limit=50&q=`, `POST /database/sql {sql, confirmed}`. Không sửa backend.
- Hai phần theo `?xem=`: «Xem bảng» (danh sách 35 bảng có ô lọc tên; chọn bảng `?bang=`, tìm trong mọi cột `?tim=` do máy chủ tìm; bấm một dòng mở tờ trượt xem đủ từng cột) và «Chạy SQL».
- Đổi so với bản cũ: bản cũ không có ô tìm trong bảng, cắt còn 30 dòng, ô dài bị cắt không xem được, kết quả SQL in dạng JSON thô, ghi dữ liệu phải tích ô trước. Bản mới: kết quả SQL thành bảng; câu thay đổi dữ liệu thì máy chủ trả `require_confirm` → trang mở hộp hỏi lại kèm đúng câu sẽ chạy rồi mới gửi `confirmed=true`.
- Proof: build sạch; Playwright 1440px / 390px: 0 lỗi console, 0 tràn ngang; bảng `jobs` hiện 50 / 5.389 dòng, tờ trượt 42 cột; `POST /database/sql` được giả lập bằng `page.route` (SELECT, hỏi lại, bị từ chối), không chạy câu SQL thật nào.
- Dữ kiện: máy chủ chỉ trả tối đa 50 dòng mới nhất mỗi bảng, không có phân trang; xoá dòng và xuất CSV chỉ có ở trang HTML cũ `/database`; bảng `accounts`, `runtime_settings` hiện nguyên giá trị lưu trong DB như bản cũ.

### Đợt 6 — toàn bộ màn còn lại (24/12)

- Dựng video: `/du-an-dung` (+ `/:id` sửa bản dựng), `/phim-tai-lieu`, `/lay-tiktok`, `/nguyen-lieu`, `/mau-dung`. Dùng nguyên API `/studio/api`.
- `/loai-du-lieu`: khai báo loại, danh sách và form bản ghi. Dùng nguyên API `/api/doctypes`, `/api/doc`.
- `/cashbot-khach` «Khách & mục tiêu Cashbot» thay mục «Hoàn tiền Cashbot» (trang `/cashback` cũ là bảng khách + mục tiêu chỉ đọc, không phải hoàn tiền; `/hoan-tien` tự chuyển sang).
- Backend: thêm 5 đường GET chỉ đọc `/cashback/api/{overview,users,users/{id},search,links/{id}}` trong `cashback_insights/router.py`, bọc hàm có sẵn, mở DB `mode=ro`. Cần restart `Web_Dashboard`.
- Gỡ `pages/Bridge.tsx` và thuộc tính `old` của menu: không còn mục nào dẫn sang bản cũ.
- Proof: test console 4 passed, cashback_insights 29 passed, ruff sạch, lint-imports 4 kept; Playwright 1440 + 390px không lỗi console, không tràn ngang. Lệnh ghi đều giả lập trong trình duyệt; Loại dữ liệu (DB 0 dòng) và phim từ audio xem bằng dữ liệu giả.
- Chưa thử: tải file lên, quét TikTok, xuất video, duyệt đăng bằng lệnh thật.

### Đợt 7 — trang chính là /console (24/12, chủ bot duyệt)

- `/`, `/app`, `/app/dashboard` chuyển hướng 302 sang `/console`. `/app/go/*`, `/app/settings`, `/syspanel`, `/database`… giữ nguyên. Chưa gỡ `apps/admin` và template Jinja.
- Proof: test console + logout 8 passed, 3 bộ test giao diện liên quan 39 passed, ruff sạch. Cần restart `Web_Dashboard`.

### Đợt 8: điện thoại (24/12)
Chủ bot: máy tính ổn, điện thoại chưa ổn; Claude tự thao tác như chủ bot để tìm chỗ vướng.
- Số liệu (máy chủ, chỉ đọc): `/api/admin/jobs` thêm `status=scheduled|posted`; tìm caption dùng outer join (bài Buffer không có account nên trước luôn ra 0); `overview.posted_24h`; Kho video thêm `job_schedule_ts`, `title`. Job Buffer là DONE ngay khi Buffer nhận, không phải lúc đăng.
- Khung: thanh dưới 5 nút, ô tìm màn không dấu, đổi màn về đầu trang, nút Quay lại đóng tờ trượt / hộp hỏi / menu (`lib/useBackClose.ts`), `--tab` cho các thanh cố định.
- Dải lọc dài thành ô chọn, ô số 2 cột, form thêm gập (`FoldCard`), bảng kênh và bảng tuần thành thẻ, sửa bảng Tình trạng vận hành.
- Kiểm: thao tác thật ở 390 và 360 (lệnh ghi bị chặn, trả lời giả), quét 32 màn trong menu không tràn ngang / không lỗi JS, xem lại 8 màn ở 1440. Chưa thử trên điện thoại thật.

- Đã nạp 24/12 10:10. Thêm sau đó: chủ bot tự chọn tối đa 4 màn ở thanh dưới và thứ tự (`shell/TabEditor.tsx`, `lib/useTabs.ts`, nhớ trên từng máy bằng localStorage, tên ngắn `short` trong nav). Chỉ giao diện, không cần restart.

### Đợt 9: trang đăng nhập (24/12, chủ bot duyệt)
- `/login` trả bản dựng console (`pages/Login.tsx`); chưa có bản dựng thì lùi về `templates/pages/login.html`. Cách kiểm tra mật khẩu, cookie, khoá sau 5 lần sai không đổi.
- Hết phiên khi đang dùng thì đăng nhập xong về đúng màn cũ (`lib/returnPath.ts`, chỉ nhận đường trong /console). Không còn tải Tailwind / phông từ mạng ngoài.
- Kiểm: `tests/test_login_page.py`, thao tác ở 360px với tài khoản giả trên máy chủ thử. ĐÃ NẠP 24/12 11:04.

### Đợt 10: Kho video đủ việc như bản cũ, link cũ sang màn mới (24/12, chủ bot duyệt)
- Tờ chi tiết video (`pages/VideoSheet.tsx`, API `platform/admin_api/videos.py`): xem / tải file, lý do lỗi, tự viết hoặc AI viết caption, cắt lại theo khung hình, chia phần (tính trước, duyệt rồi mới cắt), làm lại bản chống trùng. Mỗi video chỉ chạy một việc một lúc; kết quả lượt chạy hiện ngay trên tờ.
- Danh sách: lý do lỗi, nhãn chưa có caption, lọc nền tảng / lượt xem, tìm theo tên / caption / mã (trước chỉ tìm theo link), «Chỉ tải về xem».
- Link cũ (`platform/dashboard_shell/old_links.py`): mở bằng trình duyệt thì 302 sang màn mới, `?ban-cu=1` vẫn mở bản cũ. Tin Telegram: nút Studio mở `/console/du-an-dung/ID`; tin video ghi «Kho video, tìm #ID» (chữ `/console` trong tin sẽ thành lệnh bot). Màn Kho video nhận `?xem=ID`.
- Chưa có ở trang mới, nên giữ `/syspanel`, `/health/ui`, `/app/logs`, `/app/settings/classic`: cookie Gemini, chỉnh 9Router, log từng tiến trình.
- Trước khi gỡ `apps/admin`: làm nốt các mục trên, chuyển `apps/store/site/ui/build_icons.py` sang lucide của `apps/console`, bỏ `build:css` cùng các trang Jinja, sửa CI.
- Kiểm: `tests/test_video_detail_api.py`, `tests/test_old_links.py`; thao tác ở 360 và 1440 trên dữ liệu thật chỉ đọc, lệnh ghi bị chặn. Chưa chạy thật AI / ffmpeg từ màn mới. Web đã nạp 24/12 11:21; Maintenance đã nạp 11:30.

### Đợt 11: tab «Đăng lỗi» chỉ báo đỏ bài còn cần xem (24/12, chủ bot giao)
- `platform/admin_api/failed_posts.py`: bài Buffer lỗi được coi là đã xử lý khi video có bài sau trên cùng kênh, đang chờ gửi lại, tool sẽ tự xếp lại (video còn gắn đúng kênh, chưa bị bot bỏ), hoặc video đã dừng / đã đăng. API `jobs?status=attention` chỉ trả bài cần xem; `status=FAILED` vẫn trả tất cả, mỗi dòng kèm `after`.
- Lịch đăng: mặc định chỉ hiện bài cần xem, ô «Hiện cả bài lỗi đã xử lý», nhãn «Đã xếp lại, hẹn …», bấm mã video mở tờ chi tiết. Bài lỗi xếp theo lúc lỗi mới nhất. Tổng quan đếm theo cùng cách. Ba câu lỗi Buffer tiếng Anh hay gặp đã dịch.
- Dữ liệu thật 24/12 (chỉ đọc): 4.575 bài lỗi, còn 5 bài cần xem (4 bài trnvp89 ngày 21/12 đã gỡ khỏi kênh, 1 bài ngày 21/10 của kênh không còn dùng). 26 bài YouTube Threads Confesssions ngày 11/12 chờ key mở khoá khoảng 05/01, tool tự xếp lại.
- Kiểm: `tests/test_failed_posts.py`; xem ở 360 và 1440. Đã nạp 24/12 11:30.

### Đợt 12: phần còn dở sau lần rà 33 màn (24/12, chủ bot giao)
- Tổng quan: tách «thiếu caption» khỏi «chờ xếp lịch» và báo ngay đầu màn (`no_caption` trong `_buffer_channels_ops`); bấm mở Kho video lọc sẵn `?loc=READY&caption=thieu`. Lý do: `sweep_unscheduled_ready` bỏ qua video thiếu caption mà không ghi gì, Uyển Nhi có 24/24 video như vậy nên hết bài từ 15:30 23/12.
- Threads: 10 bài một trang (`offset`, `total`), ba phần «Bài cần trả lời / Tài khoản / Bài của mình», số đếm thật (trước chặn ở 1.000), tình trạng đăng nhập tính theo tài khoản đang cho chạy, đăng nhập lại từng tài khoản. `set_enabled` chỉ cần một tài khoản đang cho chạy còn đăng nhập.
- Nhật ký: log từng tiến trình (`admin_api/process_log.py`: gộp dòng lặp, kèm traceback, che khoá / token), và «Cài đặt & từ cấm».
- Màn mới «Kết nối AI» (`/ket-noi-ai`, `admin_api/ai_links.py`): cổng 9Router, thử kết nối, cookie Gemini. Khoá không gửi ra trình duyệt; file cấu hình hỏng thì không ghi đè.
- Menu: nhóm 14 mục tách thành «Khách chung», «Cashbot», «AI Store»; nhóm gập được (Ark Accordion), nhớ trên từng máy.
- `/syspanel`, `/health/ui`, `/app/logs`, `/app/settings/classic` giờ sang màn mới; `?ban-cu=1` vẫn mở bản cũ.
- Kiểm: `tests/test_console_ops.py` + test liên quan; thao tác ở 360 và 1440 trên dữ liệu thật chỉ đọc, lệnh ghi giả lập. Chưa bấm thật: lưu cổng AI, thử kết nối, đăng nhập Gemini / Threads.
- ĐÃ NẠP 13:56 24/12. 43 video thiếu caption đã có lời (24/12).

### Tắt nguồn thì dừng cả video đã lấy về (24/12, chủ bot duyệt)
- Lỗi: công tắc nguồn chỉ dừng quét; video READY đã tải về vẫn được `sweep_unscheduled_ready` xếp lịch.
- `viral_intake/source_stop.py`: tắt → NEW / READY thành FAILED «Dừng: nguồn đã tắt», bài hẹn gỡ khỏi Buffer (gỡ không được thì giữ nguyên và báo mã video); video đang cắt dở dừng khi cắt xong; bật lại → về trạng thái cũ.
- `_warn_starving_pages` thay phần tự bật nguồn của PLAN-164: chỉ nhắn, mỗi kênh một lần / 7 ngày.
- Kiểm: `tests/test_source_stop.py`, `tests/test_viral_sources.py`. Chưa bấm tắt nguồn thật trên web.
- ĐÃ NẠP 14:19 24/12. Bổ sung CHƯA NẠP: bật lại nguồn mà file đã bị dọn thì tải lại.

### Đợt sau (thứ tự đề xuất, chờ chủ bot xem kiểu dáng đợt 1)

1. ~~Kênh & key Buffer, Cài đặt~~ (xong đợt 2).
2. ~~Khách các bot, Threads~~ (xong đợt 3). Tiền hai bot + Hoàn tiền Cashbot: tách theo bảng ở trên, từng màn một, sau khi chủ bot chốt nghiệp vụ.
3. ~~Dựng video (5 màn Studio)~~ (xong đợt 6).
4. ~~Prompt AI, Từ khoá cấm, Máy chủ, Cơ sở dữ liệu, Loại dữ liệu, Tin báo Telegram~~ (xong đợt 5a-5e, 6).
5. Bổ sung phần Classic có mà API JSON chưa có (caption AI, lý do lỗi, cắt lại… ở Kho video): cần backend thêm API → giao Codex.
6. Đủ màn thì `/` và `/app` trỏ sang `/console`, gỡ `apps/admin` và các template Jinja (chủ bot duyệt trước khi gỡ).
