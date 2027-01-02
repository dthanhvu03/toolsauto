# Cấu hình ToolsAuto

Mỗi giá trị chỉ khai ở một nơi. Không tạo file cấu hình ở thư mục gốc.

| Nơi | Chứa gì | Đổi xong |
|---|---|---|
| `.env` | Tên thương hiệu, khoá, mật khẩu, cờ bật tắt | Khởi động lại app liên quan |
| `storage/db/config/store-web.env` | Khoá riêng của web Next.js | Khởi động lại `store-web` |
| `/console/cai-dat` (bảng `runtime_settings`) | Tham số chạy: lịch, giới hạn, câu mẫu | Có hiệu lực ngay, trừ mục ghi cần khởi động lại |
| `storage/db/config/*.json` | Trạng thái do app tự ghi | Không sửa tay |

Giá trị trong `/console/cai-dat` thắng `.env`. Bấm Reset để quay về `.env`.

## 1. `.env`

Chép từ [`.env.example`](../.env.example), chia 9 nhóm. File thật không commit, quyền `600`.

| Nhóm | Code đọc |
|---|---|
| 1. Thương hiệu | [`apps/brand.py`](../apps/brand.py); web: [`apps/web/next.config.ts`](../apps/web/next.config.ts), đọc lúc build |
| 2–5. Hệ thống, Telegram, AI, đăng bài | [`apps/toolsauto/config.py`](../apps/toolsauto/config.py) |
| 6–7. Bot hoàn tiền, sàn và nguồn giá | [`apps/cashback/config.py`](../apps/cashback/config.py) |
| 8. Bot bán hàng | [`apps/store/config.py`](../apps/store/config.py) |
| 9. Web khách hàng | `WebConfig` trong [`apps/cashback/web_channel.py`](../apps/cashback/web_channel.py) |

Các file trên có thêm biến hiếm dùng, kèm giá trị mặc định.

**Quy ước khi thêm biến**

- Tên viết hoa, có tiền tố của app: `STORE_`, `CASHBACK_`, `WEB_`, `SITE_`.
- Thêm vào `.env.example`, đúng nhóm, chú thích tối đa một dòng đặt phía trên.
- Không ghi chú thích cùng dòng với giá trị, không để khoảng trắng quanh dấu `=`.
- Không ghi khoá thật vào `.env.example` hay vào code.

## 2. `storage/db/config/`

Đường dẫn trong code: `config.RUNTIME_CONFIG_DIR`. Bản sao lưu cũ để ở `archive/`.

| File | Mục đích |
|---|---|
| `store-web.env` | Khoá của web Next.js |
| `9router_config.json`, `9router_runtime.json` | Cổng AI: địa chỉ, model, trạng thái |
| `gemini_cookies.json`, `shopee_affiliate_cookies.json` | Cookie đăng nhập |
| `buffer_channels.json`, `buffer_cooldown.json`, `key_registry.json` | Kênh, khoá Buffer, giờ nghỉ |
| `threads_growth_accounts.json` | Tài khoản Threads: `handle`, `profile`, quyền (`primary`, `social`, `floor`), hạn mức |
| `site_*.json` | Bộ đệm của web |

## 3. Thư mục dữ liệu

`STORAGE_LAYOUT_MODE=storage` (mặc định) để mọi thứ dưới `storage/`. `legacy` chỉ dành cho bản cài cũ.

| Biến trong code | Đường dẫn |
|---|---|
| `CONTENT_DIR` | `storage/media/content/` |
| `REUP_DIR` | `storage/media/reup/` |
| `THUMB_DIR` | `storage/media/thumbs/` |
| `THREADS_MEDIA_DIR` | `storage/media/threads/` |
| `PROFILES_DIR` | `storage/profiles/` |
| `LOGS_DIR` | `storage/logs/` |

Không ghi cứng đường dẫn trong code, import từ `toolsauto.config`.

## 4. File vận hành

| File | Vai trò |
|---|---|
| [`ecosystem.config.js`](../ecosystem.config.js) | Tiến trình PM2 |
| [`deploy/`](../deploy) | Dịch vụ systemd |
| [`apps/toolsauto/core/pm2_apps.py`](../apps/toolsauto/core/pm2_apps.py) | Tên và mô tả tiến trình |

Cây thư mục: [TREE.md](TREE.md).
