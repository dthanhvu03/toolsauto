/** Bỏ dấu, viết thường: gõ «gia ban» vẫn ra «Giá bán». */
export const plain = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/gi, "d").toLowerCase().trim();
