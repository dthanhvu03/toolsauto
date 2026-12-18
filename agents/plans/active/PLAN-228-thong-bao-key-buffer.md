# PLAN-228 — Thông báo tình trạng key ở trang Key Buffer

**Executor:** Claude Code (chủ bot yêu cầu trực tiếp 17/12)

- `app/features/buffer/health.py` (mới): mỗi key một request (`ChannelState`, purpose `status`), 6 giờ / lần, đang lỗi thì 3 giờ / lần; lưu `storage/db/config/buffer_health.json` (chỉ mã băm key). Key đang bị khoá 429 thì không gọi.
- API `/api/buffer/keys` thêm `health`; `GET /api/buffer/keys/alerts`; `POST /api/buffer/keys/check` (nút «Kiểm tra lại», cách nhau 30 giây).
- Maintenance gọi `refresh` mỗi vòng (tự giữ nhịp). Web: khung «Thông báo» + huy hiệu số lỗi ở menu React. Menu Jinja cũ chưa có huy hiệu.
- **Proof:** 4 test mới đạt; `tests/test_buffer*.py` 441 đạt, 30 hỏng ở `test_buffer_cluster*` có từ trước; chụp 390 / 1280 px với dữ liệu thật, không lỗi JS, không tràn ngang.
- **LIVE 01:18Z 17/12** (Claude đưa build + restart, chủ bot đồng ý). Uyển Nhi đã tự xếp bài lại. Chưa commit.
