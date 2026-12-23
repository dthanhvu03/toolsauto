// Chữ không dấu để so khớp («Chuột» → «chuot»). NFKD: tên món hay dùng chữ kiểu «𝐂𝐢𝐧𝐝𝐲» cũng về chữ thường.
export const fold = (s: string) => s.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/đ/g, "d");
export const hasMarks = (s: string) => /\p{M}|đ/iu.test(s.normalize("NFD"));
export const tokens = (s: string) => s.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
