// Mời bạn (PLAN-288). Khách mở link mời thì trình duyệt nhớ mã 30 ngày; lúc đăng nhập máy chủ web gửi kèm mã cho kênh web
// (lib/login-route.ts), lõi bot quyết định có gắn hay không. Câu chữ dùng ở cả máy chủ và trình duyệt.
export const INVITE_COOKIE = "md_moi";
export const INVITE_DAYS = 30;
export const INVITE_CODE = /^[A-Za-z0-9]{6}$/;

export const INVITE_WHY: Record<string, string> = {
  unknown: "Mã mời không đúng. Bạn xem lại mã 6 ký tự nhé.",
  self: "Đây là mã mời của chính bạn. Bạn gửi mã này cho bạn bè nhé.",
  already: "Bạn đã nhập mã mời rồi, mỗi người chỉ nhập một lần.",
  old_user: "Mã mời chỉ dành cho người mới: chưa tạo link nào và dùng chưa quá 7 ngày.",
  mutual: "Bạn đã mời người này rồi nên không nhập mã của họ được.",
  disabled: "Chương trình mời bạn đang tạm nghỉ.",
};
