# TunoShop Sniper

App Windows canh kho và mua nhanh hàng của tunoshop.site (nguồn hàng thứ hai của AI Store). Đây là bản `.exe` đóng sẵn của bên ngoài, kho này không có mã nguồn.

## Chạy

```bash
/home/vu/toolsauto/apps/tuno_sniper/run.sh
```

Đang mở sẵn thì lệnh chỉ báo PID. Lần đầu: gõ `/apikey` trong bot Telegram của TunoShop, dán khoá vào app, bấm Đăng nhập.

## File

- `bin/TunoShop-Sniper.exe`: nằm ngoài git. Mất thì tải lại từ [Google Drive](https://drive.google.com/file/d/1SZx772-hn_kAmoXwXq-jwmTEvN9QdOSd/view) và giải nén vào `bin/`.
- `run.sh` chỉ mở đúng bản đã kiểm tra ngày 24/12/2026 (SHA-256 ghi trong file). Có bản mới thì kiểm tra lại rồi sửa mã đó.
- Dữ liệu app nằm trên Windows: `%APPDATA%\site.tunoshop.sniper` và `%LOCALAPPDATA%\site.tunoshop.sniper`.

## Mua dự trữ cho AI Store

Trong app: Auto-Snipe → «Thư mục» → chọn `D:\AI-Store-Du-Tru`, bật «Tự động lưu file .txt ngay khi săn trúng». Bot tự nhập kho và giao cho khách (PLAN-267, `apps/store/reserve.py`). File bot không nhận ra thì chuyển sang `CAN-XEM` và nhắn admin.

Bot tách mỗi tài khoản thành một file: `CON-HANG` (đang bán), `DA-GIAO` (tên file có số đơn), `LOI-NGUNG-BAN` (kéo file từ `CON-HANG` sang đây là bot ngừng bán). Lô gốc nằm ở `da-nhap`. Cách dùng ghi trong `DOC-TRUOC.txt` ở thư mục đó.

## Dùng chung ví với AI Store

Nếu app dùng cùng tài khoản TunoShop với `TUNO_API_KEY` của AI Store:

- App mua hết tiền ví thì đơn của khách phải chờ nạp ví.
- AI Store đối chiếu mỗi lần mua bằng lịch sử ví trước / sau (`apps/store/fulfill.py`, `_attempt_once`). App mua đúng lúc bot đang mua thì đơn của bot có thể ghi sai mã đơn, sai giá vốn, hoặc rơi vào «chưa rõ».

Muốn tách hẳn thì dùng một tài khoản TunoShop khác cho app.
