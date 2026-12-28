# PLAN-273 — Canh bất thường, nhắn Telegram chủ bot

**Executor:** Claude Code (chủ bot giao trực tiếp 28/12/2026) · **Trạng thái:** đang chạy từ 28/12

## Phạm vi
- `scripts/ops_alert.py` + `deploy/ops/ops-alert.{service,timer}`: 5 phút soát một lần, tách khỏi mọi bot. Chỉ đọc và nhắn tin, không tự sửa gì.
- Canh: dịch vụ systemd, tiến trình pm2, tự sập, web, nhịp bot cashback, Muse / AI, sao lưu trong máy (quá 30 giờ), sao lưu ngoài máy, ổ đĩa, máy ngủ.
- RAM và hàng đợi đã có Maintenance canh nên không làm lại.

## Luật báo
- Thấy lỗi 2 lượt liền mới báo, ổn 2 lượt liền mới báo hết, còn lỗi thì nhắc sau 24 giờ. Bình thường thì im.
- Gửi lỗi thì giữ tin trong `storage/db/config/ops_alert_state.json`, lượt sau gửi lại.

## Proof
- `tests/test_ops_alert.py`: 15 ca qua, ruff sạch. Lần chạy khô đầu tiên bắt đúng lúc Muse không mở được.

## Giới hạn
- Máy tắt hoặc mất mạng thì không nhắn được; khi máy chạy lại mới báo đã nghỉ bao lâu.

## Cài / gỡ
- Cài: chép 2 file vào `/etc/systemd/system/`, `systemctl daemon-reload`, `systemctl enable --now ops-alert.timer`.
- Tắt: `systemctl disable --now ops-alert.timer`.
