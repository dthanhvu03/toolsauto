const TZ = "Asia/Ho_Chi_Minh";
const dayTime = new Intl.DateTimeFormat("vi-VN", { timeZone: TZ, hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit" });
const dayKey = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" });
const clock = new Intl.DateTimeFormat("vi-VN", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });

/** Giây epoch → «18:30 24/12» giờ Việt Nam; hôm nay / ngày mai thì ghi chữ cho dễ đọc. */
export function when(ts?: number | null): string {
  if (!ts) return "—";
  const date = new Date(ts * 1000);
  const today = dayKey.format(new Date());
  const tomorrow = dayKey.format(new Date(Date.now() + 86_400_000));
  const key = dayKey.format(date);
  if (key === today) return `${clock.format(date)} hôm nay`;
  if (key === tomorrow) return `${clock.format(date)} ngày mai`;
  return dayTime.format(date).replace(",", "");
}

/** «3 phút trước», «2 giờ trước», «5 ngày trước». */
export function ago(ts?: number | null): string {
  if (!ts) return "chưa có";
  const sec = Math.max(0, Math.floor(Date.now() / 1000 - ts));
  if (sec < 90) return "vừa xong";
  if (sec < 3600) return `${Math.floor(sec / 60)} phút trước`;
  if (sec < 86_400) return `${Math.floor(sec / 3600)} giờ trước`;
  return `${Math.floor(sec / 86_400)} ngày trước`;
}

export const num = (n: number) => new Intl.NumberFormat("vi-VN").format(n);

/** Chuỗi ngày giờ ISO từ máy chủ → cùng kiểu chữ với `when`. */
export function whenIso(iso?: string | null): string {
  if (!iso) return "—";
  const ms = Date.parse(iso.includes("T") || iso.includes("Z") ? iso : iso.replace(" ", "T"));
  return Number.isFinite(ms) ? when(Math.floor(ms / 1000)) : iso;
}

export function agoIso(iso?: string | null): string {
  if (!iso) return "chưa có";
  const ms = Date.parse(iso.includes("T") || iso.includes("Z") ? iso : iso.replace(" ", "T"));
  return Number.isFinite(ms) ? ago(Math.floor(ms / 1000)) : iso;
}

/** Tiền Việt: «1.250.000đ». Không có số thì gạch. */
export const vnd = (n?: number | null) => (n == null ? "—" : `${num(Math.round(n))}đ`);
