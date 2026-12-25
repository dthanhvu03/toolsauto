export const vnd = (n: number) => n.toLocaleString("vi-VN") + "đ";

/** 12.300 → «12K», 1.250.000 → «1,3tr» (nhãn ngắn trên ảnh). */
export function short(n: number): string {
  if (n >= 1_000_000) return (Math.round(n / 100_000) / 10).toString().replace(".", ",") + "tr";
  if (n >= 1_000) return Math.round(n / 1_000) + "K";
  return n + "đ";
}

/** 3.243.000 → «3,2tr», 12.300 → «12,3k». */
export const compact = (n: number) =>
  n >= 1_000_000 ? short(n) : n >= 1000 ? (Math.round(n / 100) / 10).toString().replace(".", ",") + "k" : String(n);

/** Câu dùng chung với bot («Mở ví trong bot…»): trên web thì ví, hỗ trợ đã có trang riêng. */
export const onWeb = (text: string) => text.replaceAll(" trong bot", "");
