// PLAN-244: nhu cầu của khách = một nhóm từ tìm kiếm có nghĩa. Dùng cho ô tìm kiếm (gõ không dấu, gõ theo nhu cầu)
// và cho `?need=` ở /ma-giam-gia. `any`: món khớp MỘT trong các cụm; `kw`: góc hàng đã quét được ưu tiên;
// `near`: món gần đúng khi không có món khớp; `market`: chữ gửi nguồn tìm ngoài ("" = không gọi, kho web đủ dùng).
import { fold, hasMarks } from "./text";

export type Need = {
  slug: string; label: string; alias: string[]; any: string[]; kw?: string[]; not?: string[]; near?: string[];
  cats?: string[]; groups?: string[]; market: string; landing?: boolean;
};

export const NEEDS: Need[] = [
  { slug: "tai-nghe", label: "tai nghe", alias: ["tai nghe", "tai nghe bluetooth"], any: ["tai nghe"], kw: ["tai nghe bluetooth"], not: ["hộp đựng", "ốp", "giá treo"],
    groups: ["Điện tử"], market: "tai nghe", landing: true },
  { slug: "sac-nhanh", label: "sạc", alias: ["sạc", "sạc nhanh", "củ sạc", "cáp sạc", "sạc dự phòng", "đồ sạc"], any: ["sạc nhanh", "củ sạc", "cáp sạc", "sạc dự phòng", "dây sạc"],
    kw: ["củ sạc nhanh", "cáp sạc", "sạc dự phòng"], cats: ["dien"], groups: ["Điện tử"], market: "sạc nhanh", landing: true },
  { slug: "do-o-tro", label: "đồ ở trọ", alias: ["đồ ở trọ", "đồ phòng trọ", "đồ trọ", "đồ dùng phòng trọ", "ở trọ"],
    any: ["kệ", "móc treo", "móc dán", "hộp đựng", "giỏ đựng", "quạt mini", "ổ cắm", "cây lau nhà", "đèn ngủ", "đèn bàn", "chăn ga", "rèm", "khăn tắm"],
    cats: ["nha"], groups: ["Bách hoá"], market: "", landing: true },
  { slug: "vali", label: "vali", alias: ["vali", "va li", "vali kéo"], any: ["vali", "va li"], not: ["đồ chơi", "trẻ em", "cho bé"], near: ["túi du lịch", "xách du lịch", "balo"], market: "vali", landing: true },
  { slug: "ao-am", label: "áo ấm", alias: ["áo ấm", "áo mùa đông", "áo giữ nhiệt", "áo khoác ấm"], any: ["áo khoác", "áo len", "áo giữ nhiệt", "giữ nhiệt", "áo hoodie", "áo nỉ", "áo phao"],
    not: ["bình", "chống nắng"], cats: ["nu", "nam"], groups: ["Thời trang"], market: "áo khoác", landing: true },
  { slug: "skincare", label: "skincare", alias: ["skincare", "chăm sóc da", "dưỡng da", "skincare dưới 200k", "mỹ phẩm"],
    any: ["sữa rửa mặt", "tẩy trang", "kem chống nắng", "serum", "toner", "kem dưỡng", "mặt nạ"], cats: ["dep"], groups: ["Làm đẹp"], market: "", landing: true },
  { slug: "do-hoc-tap", label: "đồ học tập", alias: ["đồ học tập", "dụng cụ học tập", "đồ đi học", "đồ dùng học tập"],
    any: ["bàn phím", "chuột không dây", "chuột bluetooth", "giá đỡ", "đèn bàn", "balo", "tai nghe", "bút", "sổ tay"], not: ["trẻ em", "cho bé", "ô tô", "đồ chơi", "phủ", "vệ sinh", "puller"],
    cats: ["dien", "nha", "thethao"], groups: ["Điện tử"], market: "", landing: true },
  { slug: "chuot", label: "chuột", alias: ["chuột", "chuột máy tính", "chuột không dây"], any: ["chuột"], kw: ["chuột không dây"], cats: ["dien"], groups: ["Điện tử"], market: "chuột không dây" },
  { slug: "den-hoc", label: "đèn học", alias: ["đèn học", "đèn bàn", "đèn bàn học"], any: ["đèn học", "đèn bàn", "đèn để bàn", "đèn ngủ để bàn"], not: ["đồ chơi", "bàn phím"], near: ["đèn ngủ", "đèn"], cats: ["nha", "dien"], market: "đèn học" },
  { slug: "quat-mini", label: "quạt mini", alias: ["quạt mini", "quạt cầm tay", "quạt tích điện"], any: ["quạt mini", "quạt cầm tay", "quạt tích điện", "quạt sạc", "quạt kẹp", "quạt để bàn"], near: ["quạt"], not: ["lì xì", "xếp", "đồ chơi"], market: "quạt mini" },
];

export const POPULAR = ["tai nghe", "sạc nhanh", "vali", "áo ấm", "đèn học", "quạt mini", "đồ ở trọ", "skincare dưới 200K"];

export const needBySlug = (slug?: string) => NEEDS.find((n) => n.landing && n.slug === slug);

/** «sac», «Sạc», «do o tro» → nhu cầu tương ứng. Gõ có dấu thì phải đúng dấu («sắc» không phải «sạc»). */
export function needOf(q: string): Need | undefined {
  const s = q.normalize("NFC").toLowerCase().replace(/\s+/g, " ").trim(), marked = hasMarks(s), f = fold(s);
  return NEEDS.find((n) => n.alias.some((a) => marked ? a === s : fold(a) === f));
}
