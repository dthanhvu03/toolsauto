// PLAN-245: các gu khách chọn. `any`: tên món chứa một trong các cụm (có dấu, đúng cả từ); `cats`: chỉ xét các ngành này.
// Danh sách tách riêng khỏi phần đọc kho để component trên máy khách dùng được.
export type Gu = { slug: string; label: string; zone: "mac" | "song"; hint: string; cats: string[]; any?: string[]; not?: string[] };

const WEAR = ["nu", "nam", "tetnu", "tetnam", "thethao"];
const HER = ["nu", "tetnu"];

export const GUS: Gu[] = [
  { slug: "basic", label: "Basic tối giản", zone: "mac", hint: "Trơn, dễ phối", cats: WEAR, any: ["basic", "trơn", "tối giản", "cổ tròn", "form suông"], not: ["lót", "chống trơn"] },
  { slug: "banh-beo", label: "Bánh bèo", zone: "mac", hint: "Nơ, ren, tiểu thư", cats: HER, any: ["bánh bèo", "tiểu thư", "nơ", "ren", "bèo", "công chúa", "babydoll", "dịu dàng", "xoè", "xòe", "phồng"], not: ["lót"] },
  { slug: "sexy", label: "Sexy quyến rũ", zone: "mac", hint: "Ôm dáng, hai dây", cats: HER, any: ["sexy", "quyến rũ", "gợi cảm", "hở lưng", "hai dây", "2 dây", "ôm body", "body", "ôm dáng", "cúp ngực", "đồ ngủ", "váy ngủ", "nội y", "trễ vai", "xẻ tà", "ôm eo"], not: ["sữa tắm", "nam", "công sở", "form rộng"] },
  { slug: "nang-tho", label: "Nàng thơ", zone: "mac", hint: "Váy dài, hoa nhí", cats: HER, any: ["nàng thơ", "hoa nhí", "voan", "váy dài", "dáng dài", "đũi", "maxi", "midi", "linen"], not: ["lót"] },
  { slug: "y2k", label: "Y2K", zone: "mac", hint: "Croptop, cạp trễ", cats: HER, any: ["y2k", "croptop", "baby tee", "babytee", "cạp trễ", "cạp thấp", "ống loe", "crop"], not: ["lót"] },
  { slug: "han-quoc", label: "Hàn Quốc", zone: "mac", hint: "Ulzzang, cardigan", cats: WEAR, any: ["hàn quốc", "ulzzang", "korea", "cardigan", "kiểu hàn", "style hàn"] },
  { slug: "street", label: "Street cá tính", zone: "mac", hint: "Rộng, unisex", cats: WEAR, any: ["streetwear", "cá tính", "oversize", "oversized", "local brand", "form rộng", "unisex", "hiphop", "cargo", "baggy", "túi hộp", "bomber", "hoodie"] },
  { slug: "vintage", label: "Vintage", zone: "mac", hint: "Retro, kẻ caro", cats: [...WEAR, "nha", "dien"], any: ["vintage", "retro", "cổ điển", "caro", "kẻ caro"], not: ["bóng đá"] },
  { slug: "cong-so", label: "Công sở", zone: "mac", hint: "Sơ mi, thanh lịch", cats: HER, any: ["công sở", "thanh lịch", "sơ mi", "blazer", "vest", "chân váy bút chì"] },
  { slug: "di-tiec", label: "Sang chảnh đi tiệc", zone: "mac", hint: "Lụa, nhung, dự tiệc", cats: HER, any: ["dự tiệc", "đi tiệc", "sang chảnh", "sang trọng", "quý phái", "nhung", "lụa", "satin", "dạ hội"], not: ["lót"] },
  { slug: "lich-lam", label: "Lịch lãm", zone: "mac", hint: "Đồ nam: polo, quần âu", cats: ["nam", "tetnam"], any: ["polo", "sơ mi", "quần âu", "quần tây", "lịch lãm", "vest", "kaki", "blazer"] },
  { slug: "nang-dong", label: "Năng động", zone: "mac", hint: "Gym, yoga, chạy bộ", cats: ["thethao", "nam", "nu"], any: ["thể thao", "gym", "yoga", "chạy bộ", "jogger", "cầu lông", "tập"] },
  { slug: "am-ap", label: "Ấm áp mùa đông", zone: "mac", hint: "Áo khoác, len, nỉ", cats: WEAR, any: ["áo khoác", "áo len", "giữ nhiệt", "nỉ", "áo phao", "áo dạ", "dạ ép", "lót lông", "giữ ấm"] },
  { slug: "tet", label: "Tết truyền thống", zone: "mac", hint: "Áo dài, gấm", cats: ["nu", "nam", "tetnu", "tetnam"], any: ["áo dài", "gấm", "cách tân", "truyền thống"], not: ["quần áo dài"] },
  { slug: "goc-ban", label: "Góc bàn xinh", zone: "song", hint: "Đèn, bàn phím, decor", cats: ["nha", "dien", "tetdc"], any: ["decor", "để bàn", "đèn ngủ", "bàn phím", "chuột không dây", "giá đỡ", "trang trí phòng", "đèn led"] },
  { slug: "de-thuong", label: "Dễ thương", zone: "song", hint: "Gấu bông, nhân vật", cats: ["nu", "nha", "dien", "dochoi", "tetdc"], any: ["cute", "dễ thương", "đáng yêu", "gấu bông", "hoạt hình", "sanrio", "kitty", "capybara", "kuromi", "labubu"] },
  { slug: "cong-nghe", label: "Mê công nghệ", zone: "song", hint: "Tai nghe, sạc, loa", cats: ["dien"] },
  { slug: "skincare", label: "Mê skincare", zone: "song", hint: "Rửa mặt, serum, nắng", cats: ["dep"] },
  { slug: "an-vat", label: "Hội ăn vặt", zone: "song", hint: "Bánh, khô gà, hạt", cats: ["anvat", "tet"], any: ["ăn vặt", "khô gà", "khô bò", "bánh", "kẹo", "snack", "hạt", "rong biển", "bánh tráng", "mứt", "cơm cháy", "chocolate", "socola"], not: ["nồi", "khuôn", "chó", "mèo"] },
  { slug: "gon-nha", label: "Nhà cửa gọn gàng", zone: "song", hint: "Kệ, hộp, lau nhà", cats: ["nha", "tetdc"], any: ["kệ", "hộp đựng", "giỏ", "móc", "lau nhà", "lau sàn", "rèm", "khăn", "chăn ga", "tủ", "nước lau"] },
  { slug: "thu-cung", label: "Nuôi thú cưng", zone: "song", hint: "Chó, mèo", cats: ["thucung"] },
  { slug: "me-va-be", label: "Mẹ và bé", zone: "song", hint: "Bỉm, sữa, đồ bé", cats: ["be"] },
  { slug: "do-choi", label: "Đồ chơi, mô hình", zone: "song", hint: "Lắp ráp, búp bê", cats: ["dochoi"] },
];
// Gu có kho món riêng do bot quét (PLAN-246, `cashback_bot/gu_scan.py`); gu còn lại chia từ kho ngành.
export const SCANNED = GUS.filter((g) => (g.zone === "mac" && g.slug !== "nang-dong") || g.slug === "goc-ban" || g.slug === "de-thuong").map((g) => g.slug);
export const MAX_GU = 3;
export const PRICES = [100, 200, 500] as const;
export const guBySlug = (s: string) => GUS.find((g) => g.slug === s);
