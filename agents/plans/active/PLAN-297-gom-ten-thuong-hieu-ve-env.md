# PLAN-297: Tên shop, tên miền, tên bot, link Zalo khai một lần trong `.env`

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «có em, gom về .env rồi đóng lại file zip đi em»)
- Trạng thái: ĐANG CHẠY từ 07:52Z 02/01/2027 (chủ bot duyệt)

Trước: tên ghi thẳng trong 11–24 file, bot hoàn tiền có hai tên biến khác nhau.
Sau: `apps/brand.py` đọc `.env`, Cashbot / AI Store / ToolsAuto lấy tên từ đó; web Next.js lấy qua `next.config.ts` lúc build.

Biến: `STORE_SHOP_NAME`, `STORE_BOT_USERNAME`, `CASHBACK_BOT_USERNAME`, `CASHBACK_ZALO_URL`, `CASHBACK_ZALO_NAME`, `SITE_NAME`, `SITE_DOMAIN`, `SHOP_ZALO_URL`.
Tên biến cũ (`STORE_CASHBOT_USERNAME`, `STORE_CASHBOT_ZALO_URL`, `STORE_SITE_NAME`, `STORE_SITE_HOSTS`, `WEB_SITE_URL`, `WEB_PUSH_SUBJECT`) vẫn đọc được.
Giữ nguyên chữ khách thấy. Không đụng tài khoản Threads, kênh Buffer, GA4.

Kèm theo (chủ bot giao cùng ngày): `.env` và `.env.example` cùng khuôn 9 nhóm, `docs/CONFIG.md` viết lại, 30 bản sao lưu cũ trong `storage/db/config` chuyển vào `archive/`.

Proof: 7.424 bài thử đạt; trang web Python cũ / mới giống từng byte; 6 trang trên tên miền thật 200; username hai bot trong `.env` khớp Telegram getMe.
Rollback: `git revert` commit này, chép `storage/data/backups/env-before-plan297-20270102` về `.env`, build web, restart.
