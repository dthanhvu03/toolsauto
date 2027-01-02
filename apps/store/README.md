# AI Store và web deal (`store_bot/`)

Hai phần dùng chung `storage/data/store.sqlite`:

| Phần | Chạy | Việc |
|---|---|---|
| Bot Telegram `@aipass_shop_bot` | systemd `store-bot` (`python -m store`) | khách mua tài khoản AI, nạp tiền; admin `/admin`. Nguồn hàng FatCat (`upstream.py`, `fulfill.py`) |
| API + web deal | systemd `store-api` (`python -m store.api_server`), cổng 8091 | API đại lý, webhook nạp SePay, và web chondogiadung.id.vn (qua Cloudflare tunnel) |

Hàng dự trữ (PLAN-267, `reserve.py`): bot nhập file .txt trong `STORE_RESERVE_DIR` (mặc định `D:\AI-Store-Du-Tru`) và giao trước khi gọi nguồn.

Kiểm acc Muse trước khi giao (PLAN-275, `live_check.py`): bật khi có `MUSE_CHECK_PROXY`; món cần kiểm ở `STORE_MUSE_CHECK_PRODUCTS` (mặc định 55).

Khuyến mãi có hạn (PLAN-268): state `promo:<món>`, áp vào giá lúc đọc (`db._with_promo`); `products.price` luôn là giá thường.

Mã giảm giá (PLAN-269): state `coupon:<MÃ>`, lượt dùng đếm từ `orders.coupon` + `topups.coupon`. Mọi giá khách trả tính ở `db._sale_unit`.

Đơn của shop (PLAN-270): `/admin` → «🧾 Đơn của shop», callback `odl` / `odv`, chỉ đọc; lời từng đơn tính ở `db.SoldOrder.profit`.

Khởi động lại: `ta restart store`. Môi trường `venv`. Cài systemd: `deploy/store/README.md`.

## Code ở đâu

| Thư mục | Chứa gì | Cửa vào |
|---|---|---|
| `screens/` | các màn của bot, mỗi nhóm một file (khách: `browse`, `checkout`, `wallet`; admin: `admin`, `sources`, `pricing_admin`…) | `bot.py` |
| `repo/` | đọc ghi SQLite: `orders`, `purchases`, `topups`, `money`… | `db.py` |
| `texts/` | câu chữ theo màn | `messages.py` |

Link giới thiệu của shop (`STORE_REFERRAL_LINKS`, `referral.py`) tự gắn vào mô tả món nguồn lúc đồng bộ.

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

Test: `venv/bin/python -m pytest tests/test_store_*.py -q`
