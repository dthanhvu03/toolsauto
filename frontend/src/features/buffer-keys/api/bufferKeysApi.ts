import { getJson, sendJson } from "@/shared/api/http";

export type BufferChannel = { id?: string; name: string; service?: string };

export type KeyNotice = { level: "error" | "warn"; text: string };

export type KeyHealth = {
  notices: KeyNotice[];
  /** Giây epoch lần Buffer trả lời gần nhất. */
  checked_at: number | null;
  quota: { limit: number; remaining: number } | null;
};

export type BufferAccount = {
  slot: number;
  label: string;
  /** Key đã che, vd «f8pL····Y1DI» — API không bao giờ trả key thật. */
  mask: string;
  enabled: boolean;
  channels: BufferChannel[];
  /** null khi key đang tắt. */
  health?: KeyHealth | null;
};

/** Kênh đã quét nhưng code đăng bài chưa hỗ trợ nền tảng đó (vd YouTube) — không có trong danh sách gắn nguồn. */
export type UnsupportedChannel = { id: string; name: string; service: string; slot: number };

export type SaveResult = { ok: boolean; message: string; account?: { slot: number; label: string; mask: string } };

export function fetchBufferKeys() {
  return getJson<{ accounts: BufferAccount[]; unsupported?: UnsupportedChannel[] }>("/api/buffer/keys");
}

/** Không có slot → thêm key mới vào slot kế tiếp; có slot → chỉ thay key của slot đó. */
export function saveBufferKey(body: { slot?: number; label?: string; secret: string }) {
  return sendJson<SaveResult>("/api/buffer/keys", "POST", body);
}

/** Đổi tên hiển thị của một slot (key giữ nguyên). */
export function renameBufferKey(slot: number, label: string) {
  return sendJson<SaveResult>(`/api/buffer/keys/${slot}`, "PATCH", { label });
}

/** Số lỗi cần xử lý — cho huy hiệu ở menu. */
export function fetchBufferAlerts() {
  return getJson<{ errors: number }>("/api/buffer/keys/alerts");
}

/** Hỏi Buffer ngay tình trạng các key. */
export function checkBufferKeys() {
  return sendJson<SaveResult>("/api/buffer/keys/check", "POST");
}
