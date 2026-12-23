import type { Tone } from "@/ui/Badge";

type Label = { text: string; tone: Tone };

/** Trạng thái video trong kho → chữ nghiệp vụ. */
const VIDEO: Record<string, Label> = {
  NEW: { text: "Mới về, chờ xử lý", tone: "water" },
  PROCESSING: { text: "Đang xử lý", tone: "warn" },
  READY: { text: "Sẵn sàng đăng", tone: "leaf" },
  BOOST_PENDING: { text: "Chờ đẩy bài", tone: "water" },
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

export const VIDEO_FILTERS = ["NEW", "PROCESSING", "READY", "BOOST_PENDING", "POSTED", "FAILED", "DUPLICATE"] as const;
