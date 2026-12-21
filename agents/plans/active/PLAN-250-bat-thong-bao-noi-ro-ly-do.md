# PLAN-250 — Bật thông báo: nói rõ lý do hỏng, gửi thử ngay

Executor: Claude Code (chủ bot báo lỗi 21/12/2026: bật báo mã trên PC, không thấy gì) · Trạng thái: đã nạp web 21/12

- Dữ kiện: máy chủ chỉ có 2 đăng ký, đều Apple; PC chưa từng tới `/push/topic`. Việc bật dừng trong trình duyệt và web nuốt lỗi.
- Sửa: `web/lib/push.ts` dùng chung cho báo mã / báo ví: nhắc khi hộp hỏi bị giấu, lý do riêng cho chặn / đóng hộp / không có dịch vụ đẩy / máy chủ lỗi, thông báo thử sau khi bật, nút gửi thử, GA `push_fail` (reason).
- Proof: Playwright 6 tình huống (PC) + 2 (điện thoại) qua; thông báo thử hiện qua service worker thật. Đăng ký đẩy là giả lập.
- Chưa kiểm: trình duyệt PC thật của chủ bot.
