# PLAN-221 — Thử một nguồn giá Shopee trả phí thay phần ChoCode hết lượt

| Thông tin | Nội dung |
|---|---|
| Trạng thái | Chờ chủ bot tạo tài khoản / duyệt chi phí |
| Người làm | Claude Code |

## Vì sao
ChoCode Shopee API gói free 1000/tháng đã hết (429 từ 11/12). Việc tra hàng loạt (giá deal trên web, giá Flash dự phòng,
tìm món rẻ hơn) không nên chuyển sang cầu nối: một Chrome, một tài khoản, xếp hàng chung với link rút gọn của khách.

## Ứng viên (theo kết quả tìm kiếm 12/12, chưa kiểm)
- Apify actor Shopee (product/flash sale): trả theo lượt, một actor ghi ~$1 / 1000 deal.
- Bright Data Shopee: có gói miễn phí 5.000 lượt/tháng.

## Cách thử (khi chủ bot duyệt)
1. Chủ bot tạo tài khoản, đưa API key vào `.env` (em không đọc/in giá trị key).
2. Script thử có giới hạn: 20–30 món đang có trên web, gọi một lần, không chạy định kỳ.
3. So với giá cầu nối/AddLiveTag đã có: tỉ lệ khớp giá, thời gian trả lời, dữ liệu có phải dữ liệu giả không (bài học ChoCode TikTok).
4. Báo bảng so sánh + chi phí ước tính theo tháng → chủ bot quyết có dùng không.

## Ngoài scope
Không tự tạo tài khoản, không trả tiền, không bật nguồn mới cho web khi chưa có kết quả thử.
