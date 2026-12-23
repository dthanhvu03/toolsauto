# Cashbot (`cashback_bot/`)

Bot hoàn tiền Shopee / TikTok Shop trên Telegram và Zalo. Khách dán link sản phẩm, bot trả link affiliate kèm mức hoàn; đơn về thì cộng ví, đủ điều kiện thì rút.

| | |
|---|---|
| Chạy | systemd `cashback-bot` (`python -m cashback`), `cashback-zalo` (`python -m cashback.zalo_bot`), môi trường `venv` |
| Khởi động lại | `ta restart cashback` (hoặc `systemctl restart cashback-bot cashback-zalo`, luôn cả hai) |
| Dữ liệu | `storage/data/cashback.sqlite` (`CASHBACK_DB_PATH`); sao lưu tự động `storage/data/backups/` (giữ `CASHBACK_BACKUP_KEEP` bản) |
| Log | `storage/logs/cashback_bot.log`, `storage/logs/cashback_zalo.log` |
| Cài systemd | `deploy/cashback/README.md` |
| Test | `venv/bin/python -m pytest tests/test_cashback_*.py -q` |

## Bắt đầu đọc ở đâu

| Muốn hiểu | Mở |
|---|---|
| Luồng tin nhắn khách và nút bấm | `service.py` (lõi), `messages.py` (câu chữ), `zalo_bot.py` + `zalo_render.py` (Zalo) |
| Tạo link, giá, mức hoàn | `shopee_url.py`, `shopee_resolve.py`, `shopee_shortener.py` (cầu nối 9224), `pricing.py`, `calculator.py` |
| Đơn hàng và đồng bộ | `shopee_sync.py`, `addlivetag_orders.py`, `tiktok_sync.py`, `sync_scheduler.py` |
| Ví, đối soát, chi trả | `wallet.py`, `settlement.py`, `reconciliation.py`, `payouts.py`, `payout_gate.py` |
| Deal, nhắc sale, giữ chân | `deals.py`, `sale_calendar.py`, `engagement.py`, `price_watch.py`, `watchlist.py`, `similar.py` |
| Màn admin | `admin/` (các file `admin_*.py` ở gốc gói chỉ là lối vào cũ trỏ sang `admin/`) |
| Điều khoản, chính sách | `terms_content.py`, `POLICY_V12.md`, `TAX_PROFILES.md`, `BACKUP.md` |

Tài liệu thiết kế, điều khoản và nghiên cứu (đã duyệt): `docs/cashback/`.
