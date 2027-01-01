// Câu chữ trang ví dùng ở cả máy chủ và trình duyệt.
export const PAYOUT_STATUS: Record<string, string> = {
  requested: "Đã gửi, chờ kiểm tra", under_review: "Đang kiểm tra", needs_review: "Cần kiểm tra thêm", approved_for_payment: "Đã duyệt, chờ chuyển",
  processing: "Đang chuyển", sent_unconfirmed: "Đã chuyển, chờ ngân hàng báo", paid_confirmed: "Đã nhận tiền", paid: "Đã nhận tiền",
  rejected: "Không được duyệt, tiền về lại ví", failed: "Chuyển lỗi, tiền về lại ví", cancelled: "Đã huỷ, tiền về lại ví", returned: "Ngân hàng trả lại, tiền về lại ví",
};
/** 0 đã gửi · 1 kiểm tra · 2 chuyển khoản · 3 đã nhận: bước đang diễn ra. */
export const payoutStep = (status: string) => (PAYOUT_PAID.includes(status) ? 4 : status === "sent_unconfirmed" ? 3 : ["approved_for_payment", "processing"].includes(status) ? 2 : 1);
export const PAYOUT_PAID = ["paid_confirmed", "paid"];

const CLOSED = "Rút tiền đang tạm đóng. Đơn và tiền hoàn của bạn vẫn được ghi đủ.";
const LIMIT = "Bạn đã rút tới hạn mức của đợt này. Phần còn lại rút được ở đợt sau.";
export const WITHDRAW_WHY: Record<string, string> = {
  disabled: CLOSED, locked: CLOSED, limits_missing: CLOSED,
  no_bank: "Bạn thêm tài khoản nhận tiền ở bên dưới trước nhé.",
  pending_exists: "Bạn đang có một yêu cầu rút. Yêu cầu này xong thì tạo được yêu cầu mới.",
  below_min: "Chưa đủ số tối thiểu để rút. Tiền hoàn cộng dần khi sàn trả hoa hồng các đơn sau.",
  insufficient: "Số tiền rút được vừa thay đổi. Trang đã cập nhật, bạn xem lại nhé.",
  over_limit: LIMIT, over_request_limit: LIMIT,
  over_daily_limit: "Hôm nay bạn đã rút tới hạn mức ngày. Bạn rút tiếp từ ngày mai nhé.",
  over_monthly_limit: "Tháng này bạn đã rút tới hạn mức tháng. Bạn rút tiếp từ tháng sau nhé.",
  fund: "Tiền sàn trả chưa về đủ nên chưa rút được lúc này. Bạn thử lại sau vài ngày nhé.",
  terms: "Bạn cần đọc và đồng ý điều khoản hiện hành trước khi rút.",
  bank_cooldown: "Bạn vừa đổi tài khoản nhận tiền. Để an toàn, chờ 7 ngày rồi mới chuyển về tài khoản mới.",
};

/** Trang ví được phép quay lại sau khi đăng nhập. */
export const WALLET_PATH = /^\/vi\/(rut-tien|don-hang|moi-ban|hang|ho-tro|dieu-khoan)(\?[\w=&-]{1,80})?$/;
