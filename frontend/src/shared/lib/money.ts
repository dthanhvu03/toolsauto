// PLAN-261: ô số tiền admin gõ tay. Trước đây bỏ hết «.» «,» rồi đổi «k» thành «000», nên «20,5k» thành 205.000.
// Có đơn vị (k = nghìn, tr / m = triệu): cho một dấu thập phân «,» hoặc «.» (20,5k = 20.500; 1.2tr = 1.200.000).
// Không đơn vị: «.» «,» chỉ là dấu nhóm nghìn, mỗi nhóm đúng 3 chữ số (20.500 / 1,200,000). Còn lại → 0 (không hợp lệ).
const UNITS: Record<string, number> = { k: 1_000, tr: 1_000_000, m: 1_000_000 };

export function parseVnd(raw: string): number {
  const text = raw.trim().toLowerCase().replace(/\s+/g, "").replace(/(đ|vnd|vnđ)$/, "");
  const unit = /^(\d+(?:[.,]\d+)?)(k|tr|m)$/.exec(text);
  if (unit) {
    const value = Number(unit[1].replace(",", ".")) * UNITS[unit[2]];
    return Number.isSafeInteger(Math.round(value)) && Math.abs(value - Math.round(value)) < 1e-6 ? Math.round(value) : 0;
  }
  if (/^\d{1,3}([.,]\d{3})+$/.test(text) || /^\d+$/.test(text)) {
    const value = Number(text.replace(/[.,]/g, ""));
    return Number.isSafeInteger(value) ? value : 0;
  }
  return 0;
}
