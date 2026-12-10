# AI Store và web deal (`store_bot/`)

Hai phần dùng chung `data/store.sqlite`:

| Phần | Chạy | Việc |
|---|---|---|
| Bot Telegram `@aipass_shop_bot` | systemd `store-bot` (`python -m store_bot`) | khách mua tài khoản AI, nạp tiền; admin `/admin`. Nguồn hàng FatCat (`upstream.py`, `fulfill.py`) |
| API + web deal | systemd `store-api` (`python -m store_bot.api_server`), cổng 8091 | API đại lý, webhook nạp SePay, và web chondogiadung.id.vn (qua Cloudflare tunnel) |

Khởi động lại: `ta restart store`. Môi trường `.venv`. Cài systemd: `deploy/store/README.md`.

## Web deal (`site/`)

| File | Việc |
|---|---|
| `site/__init__.py` | dựng trang, thẻ deal (`_card`) |
| `site/deals.py`, `site/flash.py`, `site/tiktok.py` | nguồn deal cho trang chủ, Flash Sale, TikTok |
| `site/cheaper.py` | «mẫu giống rẻ hơn» (luật dùng chung với Cashbot: `cashback_bot/similar.py`) |
| `site/flash_bridge.py`, `site/shop_vouchers.py` | giá Flash và mã shop qua cầu nối Shopee (9224) |
| `site/buyer_reviews.py`, `site/proof.py` | đánh giá người mua, bằng chứng hoàn tiền |
| `site/ui/` | HTML, `app.css`, `app.js`, `icons.svg` (sinh bằng `build_icons.py`) |

CSS và HTML trong `site/ui/` đọc lại mỗi lượt nên sửa xong là lên ngay; sửa Python thì phải khởi động lại `store-api`. Trang có bộ đệm 60 giây.

Test: `.venv/bin/python -m pytest tests/test_store_*.py -q`
