import type { Tone } from "@/ui/Badge";
import { when } from "./time";

type Label = { text: string; tone: Tone };

/** Trạng thái video trong kho → chữ nghiệp vụ. */
const VIDEO: Record<string, Label> = {
  NEW: { text: "Mới về, chờ xử lý", tone: "water" },
  PROCESSING: { text: "Đang xử lý", tone: "warn" },
  READY: { text: "Sẵn sàng đăng", tone: "leaf" },
  BOOST_PENDING: { text: "Chờ đẩy bài", tone: "water" },
  REUP: { text: "Chờ xử lý lại", tone: "water" },
  DRAFTED: { text: "Đã tạo bài", tone: "leaf" },
  STUDIO: { text: "Chuyển sang dựng", tone: "water" },
  POSTED: { text: "Đã đăng", tone: "navy" },
  DUPLICATE: { text: "Trùng, bỏ qua", tone: "quiet" },
  FAILED: { text: "Lỗi / đã dừng", tone: "danger" },
};

/** Trạng thái bài lên lịch → chữ nghiệp vụ. */
const JOB: Record<string, Label> = {
  DRAFT: { text: "Bản nháp", tone: "quiet" },
  AWAITING_STYLE: { text: "Chờ chọn kiểu", tone: "warn" },
  PENDING: { text: "Chờ tới giờ", tone: "water" },
  RUNNING: { text: "Đang đăng", tone: "warn" },
  CHECKPOINT: { text: "Cần xác minh", tone: "warn" },
  DONE: { text: "Đã đăng", tone: "leaf" },
  FAILED: { text: "Đăng lỗi", tone: "danger" },
  CANCELLED: { text: "Đã huỷ", tone: "quiet" },
};

const unknown = (raw: string): Label => ({ text: raw || "Chưa rõ", tone: "quiet" });

export const videoStatus = (raw?: string | null) => VIDEO[(raw || "").toUpperCase()] ?? unknown(raw || "");
export const jobStatus = (raw?: string | null) => JOB[(raw || "").toUpperCase()] ?? unknown(raw || "");

/** Bài Buffer là DONE ngay khi Buffer nhận: chưa tới giờ thì mới là «đã hẹn», chưa phải đã đăng. */
export const bookedStatus = (raw?: string | null, at?: number | null): Label =>
  (raw || "").toUpperCase() === "DONE" && at && at * 1000 > Date.now() ? { text: `Hẹn ${when(at)}`, tone: "water" } : jobStatus(raw);

/** Lỗi hay gặp của Buffer trả về bằng tiếng Anh. */
export const jobError = (raw: string) => (/video could not be read from its url/i.test(raw) ? "Buffer không tải được video từ máy mình lúc gửi." : raw);

export const VIDEO_FILTERS = ["NEW", "PROCESSING", "READY", "BOOST_PENDING", "POSTED", "FAILED", "DUPLICATE"] as const;
