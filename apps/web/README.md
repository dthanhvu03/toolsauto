# web/ — chondogiadung.id.vn bằng Next.js (PLAN-234)

- Next.js 16 (App Router, TypeScript), chạy bằng Node riêng `/opt/node22` (không đụng Node 18 hệ thống).
- Chỉ hiển thị + SEO. Dữ liệu đọc từ store-api (Python) qua `/api/site/*`; không ghi gì, không đụng tiền.
- Màu: bảng Mộc từ `store_bot/site/ui/app.css`. Nút chính mỗi món: mua thẳng trên sàn; nút phụ: mua có hoàn.

```bash
export PATH=/opt/node22/bin:$PATH
npm ci
SITE_API_URL=http://127.0.0.1:8091 npm run build && systemctl restart store-web   # build lỗi thì KHÔNG restart
npm start                                          # 127.0.0.1:3000
```

Dịch vụ: `deploy/store/store-web.service`.
