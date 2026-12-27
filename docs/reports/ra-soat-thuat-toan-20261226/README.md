# Rà soát hàm, thuật toán, pattern — 26/12/2026

> Cập nhật 27/12: mục A–D đã vá theo PLAN-271, đã nạp 27/12. Số dòng bên dưới là của code trước khi vá. Mục E chưa làm.

Lúc rà soát chỉ đọc, chưa sửa code. 544 file Python, 6.867 hàm trong `apps/` (447 hàm độ phức tạp > 15, 91 hàm > 30).
Ruff sạch. «Dựng lại» = chạy hàm thật trên DB tạm, chặn mạng. «Đọc» = chỉ suy từ code.
«Chưa xảy ra» = đã đếm DB thật, chưa thấy dòng nào bị.

## A. Tiền — sửa trước

| # | Lỗi | Chỗ | Bằng chứng | Hướng sửa |
|---|---|---|---|---|
| A1 | AI Store: hai tiến trình cùng xử lý một đơn, FatCat từ chối cả hai. Bên A đổi sang nguồn khác và đang mua, bên B hoàn tiền khách. Nguồn vẫn trừ tiền, hàng mất. | `store/db.py` `switch_source`, `fail_upstream`, `wait_for_funds`; `store/fulfill.py` `attempt` | Dựng lại: khách được hoàn 33.000đ, ví nguồn mất 30.000đ, đơn không có hàng | Chỉ chốt khi `upstream_request_id` của đơn còn đúng bằng mã vừa bị từ chối |
| A2 | Cashback: yêu cầu rút ở `needs_review` không ghi được «đã trả» (bot báo «Cần lý do»). Bấm Từ chối / Chuyển thất bại sau khi đã chuyển thì khách rút được lần hai. | `cashback/admin/handlers/wallet.py` `_mark_paid` | Dựng lại; chưa xảy ra (2 lần rút, đều đã trả) | Truyền lý do cố định khi rời `needs_review` |
| A3 | Cashback: đơn bị giảm hoa hồng rồi huỷ rồi hoàn thành lại thì bị trừ hai lần (42.000đ còn 14.000đ). | `cashback/wallet.py` `refresh`, `_claw_partial` | Dựng lại; chưa xảy ra (0 dòng thu hồi) | Giữ số gốc của khoản từng vào ví, hoặc huỷ hẳn dòng thu hồi khi tính lại |
| A4 | Cashback: kỳ Shopee tạo xong mà nhập sao kê lỗi thì kỳ rỗng mãi, khách kẹt ở «đang giữ». | `cashback/shopee_payout.py:298` | Dựng lại; chưa xảy ra | Kỳ thiếu `statement_evidence_id` thì nhập lại (TikTok đã làm vậy) |
| A5 | Cashback: «Đối soát lại» không so lại từng dòng; một dòng lệch giữ cả kỳ. | `cashback/settlement.py` `reconcile` | Dựng lại; chưa xảy ra (12/12 kỳ khớp) | Tính lại `match_status` trong `reconcile` |
| A6 | AI Store: chuyển khoản khớp theo tên người, không xét số tiền. Mã 50.000đ hết hạn vẫn nhận 900.000đ của người khác trùng tên. | `store/db.py` `find_topup_in_text`; `store/api_server.py` `_credit_transfer` | Dựng lại | Mã kiểu tên mà số tiền lệch thì đưa admin duyệt |
| A7 | AI Store: món có cả dự trữ lẫn API thì giá CTV nhảy ngẫu nhiên (28.050 / 32.340đ) mỗi lần báo giá; 6/40 lượt bấm mua bị «giá đã đổi». Có từ lúc trộn 50/50 (26/12). | `store/db.py` `quote`, `buy`, `_source_for` | Dựng lại | Báo giá theo giá cao hơn trong hai nguồn, chỉ tung xu lúc mua |
| A8 | Cashback: link mua được nhớ trước khi lưu. Lưu lỗi thì cả ngày khách nhận link không khớp được đơn. | `cashback/service.py:1653` | Dựng lại; chưa xảy ra (80 khoá, 0 mồ côi) | Ghi khoá sau `_save_link` |
| A9 | Cashback: lô duyệt từ web lỗi một việc thì kẹt `running`, không biết việc nào đã làm. | `cashback/admin/handlers/web_batch.py:398` | Dựng lại | Bắt lỗi từng việc, lưu kết quả sau mỗi việc |
| A10 | AI Store: sau 402, phần tiền giữ chỗ không xoá; đổi nguồn thì sổ nhớ ví FatCat bị cộng khống (thật 5.000, nhớ 25.000) tới lần đọc sau. | `store/db.py` `wait_for_funds` | Dựng lại | Đặt `funds_held = 0` khi vào chờ |

## B. Nút và lịch đăng không làm đúng lời ghi

| # | Lỗi | Chỗ | Bằng chứng | Hướng sửa |
|---|---|---|---|---|
| B1 | «Chế độ chạy thử» không chặn gì, bài vẫn lên Buffer. | `platform/admin_api/mutations.py:375`, `features/buffer/adapter.py:190` | Đọc (nút), dựng lại (ô Cài đặt) | Một cờ duy nhất, đọc lúc đăng |
| B2 | Huỷ lịch xong, vòng quét xếp lại bài. | `features/buffer/queue_job.py:315`, `:825` | Dựng lại; 2 bài đã huỷ, hiện không bài nào đủ điều kiện | Bỏ qua cặp video–kênh có job mới nhất là CANCELLED |
| B3 | «Chạy lại bài lỗi» xếp cả video đã đăng hoặc đã dừng. | `mutations.py:298`, `queue_job.py:190` | Dựng lại | Chỉ nhận video READY |
| B4 | Nút Xoá hẳn / Nháp / Nhân bản trên Telegram đổi Buffer mà không đổi DB. | `features/telegram_bot/event_router.py:775` | Xoá: dựng lại; còn lại: đọc | Dùng chung hàm trạng thái với huỷ lịch |
| B5 | Hết giờ nghỉ 429, khoá Buffer vẫn bị coi là hết lượt cho tới lần đăng kế. | `features/buffer/client.py:237`, `:283` | Dựng lại | Hết cửa sổ thì coi `remaining` là chưa biết |
| B6 | Tắt nguồn không dừng video đang FAILED còn lượt thử. | `viral_intake/source_stop.py:56`, `processor.py:748` | Dựng lại | Tính cả FAILED còn lượt |
| B7 | Bài «xếp vào hàng» không lưu giờ đăng, dọn dẹp có thể xoá video trước khi Buffer lấy. | `queue_job.py:425`, `storage_cleanup_service.py:340` | Dựng lại; ít gặp | Lưu `dueAt` vào `schedule_ts` |
| B8 | «Đặt lại về mặc định» sai 38/120 ô. | `core/settings.py:366` | Dựng lại | Chụp mọi giá trị lúc khởi động |

## C. Threads, AI, video

| # | Lỗi | Chỗ | Bằng chứng | Hướng sửa |
|---|---|---|---|---|
| C1 | 1.395 câu trả lời Threads viết cho @anlinh_08_10 không bao giờ được gửi; khoảng 1.400 người bị coi là đã trả lời. | `threads/growth/worker.py:680`, `:868`; `storage.py:390` | DB thật + đọc | Chủ bot chọn: cho gửi, hoặc thôi viết. Không xả hàng tồn |
| C2 | Lần gửi «chưa rõ» không tính vào hạn mức ngày và giãn cách 14 ngày. | `threads/growth/storage.py:404`, `:622` | Dựng lại; 17 lần từ 13/12 | Đếm cả `unconfirmed` |
| C3 | Khách nhắn lại đúng câu ngắn cũ thì bot im. | `threads/growth/dm_agent.py:390`, `dm.py:120` | Dựng lại | Gộp tin cuối của mình vào chữ ký |
| C4 | AI trả rỗng với mã 200 bị coi là thành công, không chuyển cổng dự phòng. | `core/ai/pipeline.py:430` | Dựng lại | Chữ trống = lỗi |
| C5 | Cắt video theo thời gian đầu ra: tua nhanh thì lấn sang phần sau, tua chậm thì mất đoạn. Phần cuối có thể bị loại rồi xoá gốc. | `viral_intake/reup_processor.py:1098`, `core/media/video.py:130` | Dựng lại (tua nhanh, bị loại); xoá gốc: đọc | Đặt `-t` trước `-i`, nới ngưỡng theo tốc độ |
| C6 | Cắt lại video đã chia thì bị coi là trùng với phần con. | `viral_intake/processor.py:1166` | Dựng lại | Loại phần con khi tìm trùng |
| C7 | Tải lại có thể lấy nhầm file đã xử lý làm gốc. | `processor.py:1120` | Dựng lại phép chọn file | Dùng `find_source_path` |
| C8 | ffprobe quá 15 giây (máy nặng) làm hỏng hẳn video tốt. | `reup_processor.py:149`, `processor.py:418` | Dựng lại | Quá giờ thì cho thử lại |
| C9 | Ngày tính từ 7h sáng giờ Việt Nam. | `scan.py:100`, `processor.py:872` | Dựng lại | Một hàm đầu ngày VN |
| C10 | Link Facebook dạng people/pages lưu sai nguồn. | `sources.py:201` | Dựng lại | Lấy ID, từ chối `*.php` trừ `profile.php` |

## D. Mức vừa và nhẹ

- Cashback: Shopee trả `CANCEL`, nhiều chỗ chỉ biết `CANCELLED`; 5 đơn thật hiện sai chữ. Tiền không sai.
- Cashback: gửi deal giữ khoá ghi SQLite trong lúc gọi mạng (`deals.py:866`), có thể kéo theo A4, A8, A9.
- Cashback: phí MCN tính khác nhau giữa đồng bộ và sao kê; theo dõi giá hết hạn vẫn chặn tin giảm giá.
- AI Store: FatCat trả danh sách rỗng thì ẩn hết món, lượt sau báo «vừa có hàng». Ba nguồn kia đã chặn. Dựng lại.
- Web: `toVnd("1.5TR")` ra 0 nên mã giảm tính sai mức tối thiểu (`apps/web/lib/vouchers.ts:103`). Dựng lại.
- Console: trang chia thưởng có thể quay mãi sau khi huỷ lô (`CashbotShare.tsx:96`).
- Sao lưu DB giữ 7 ngày, cấu hình ghi 14.
- Lệnh khởi động lại worker không được xoá (`core/queue/worker.py:105`); đưa bài Buffer về nháp thì khoá luôn video đó.
- Xe Tết: nhận nhầm «Phương ở Hà Nội» là đặt vé; lọc từ tục lọt «đéooo» và chữ NFD; xe chạy trước khi đọc tên;
  người tặng sau xếp trước giữa các làn; đua tính chat thường là cổ vũ; thanh mục tiêu quà lớn; tạm dừng làm sai giờ
  chờ; «ạ» tính là đáp án A; kết nối TikTok chết lặng.

## E. Pattern nên gom

1. Đơn mua: mọi bước chốt phải kèm mã yêu cầu đang giữ (chặn A1).
2. Không gọi mạng khi đang mở giao dịch ghi; ghi cache sau dòng chính.
3. Một dịch vụ trạng thái job Buffer cho Telegram, console và vòng quét (B2, B3, B4, B7).
4. Một hàm đầu ngày VN, một hàm «đơn đã huỷ», một bộ so chữ tiếng Việt NFC có dấu.
5. Bỏ bản chép `viral_intake` của `core/media` và `studio/dub`. Bản chép `demucs_separate` thiếu sửa lỗi tràn RAM (đang tắt).
6. Tách các hàm quá dài: `store/api_server.py create_app` (665 dòng), `viral_intake/processor.py
   _process_viral_materials` (720), `cashback/web_channel.py create_app` (400).

## Chưa đọc

Không có lỗi ghi ở đây nghĩa là chưa kiểm, không phải sạch: phần lớn `apps/admin`; `cashback` insights, zalo_bot, phoi_do,
outfits, similar, gu_scan; `store/site` và `store/bot.py` phần màn hình admin; `toolsauto` compliance, adapters,
system_panel/service, các bộ tải Facebook / TikTok; cảnh và âm thanh overlay xe Tết.
