// PLAN-245: gom cả kho món (deal, đánh giá cao, Tết, TikTok) theo gu. Chỉ đọc kho sẵn có, tính lại mỗi phút.
import { GUS } from "./gu-list";
import { catalog, worth, type Row } from "./search";

export type Sex = "nu" | "nam" | "";
export type GuItem = Row & { gus: string[]; sex: Sex };

const has = (text: string, list: string[]) => list.some((t) => text.includes(` ${t} `));
// Đồ trẻ em không vào bất kỳ gu thời trang nào.
const KIDS = ["bé", "trẻ em", "trẻ", "em bé", "mầm non", "sơ sinh", "baby", "thiếu nhi", "học sinh tiểu học", "ăn dặm", "bé gái", "bé trai", "kid", "kids"];

// Quà tặng kèm, đồ bầu: không đại diện cho gu ăn mặc nào.
const OFF = ["dây chun", "mẹ bầu", "bà bầu", "sau sinh", "đồ lót", "quần lót", "nội y"];

let memo: { at: number; items: Promise<GuItem[]> } | null = null;

async function build(): Promise<GuItem[]> {
  return (await catalog()).map((r) => {
    const text = ` ${r.words.join(" ")} `;
    const kid = r.cat === "be" || has(text.replace(" baby tee ", " babytee "), KIDS);
    const off = has(text, OFF);
    const gus = GUS.filter((g) => !(g.zone === "mac" && (kid || off)) && (r.gu.includes(g.slug) || (!g.any || has(text, g.any)) && !(g.not && has(text, g.not)) && g.cats.includes(r.cat))).map((g) => g.slug);
    const nu = r.cat === "nu" || r.cat === "tetnu" || text.includes(" nữ "), nam = r.cat === "nam" || r.cat === "tetnam" || text.includes(" nam ");
    return { ...r, gus, sex: (nu === nam ? "" : nu ? "nu" : "nam") as Sex };
  }).sort((a, b) => worth(b) - worth(a));
}

export function guItems(): Promise<GuItem[]> {
  if (!memo || Date.now() - memo.at > 60_000) {
    const items = build();
    memo = { at: Date.now(), items };
    items.then((list) => { if (!list.length) memo = null; }, () => { memo = null; });
  }
  return memo.items;
}

/** Món hợp nhiều gu đã chọn đứng trước. Không chọn gu nào = cả kho. Món unisex hiện ở cả nam và nữ. */
export function pickItems(all: GuItem[], gus: string[], sex: Sex, maxK: number): GuItem[] {
  const score = (i: GuItem) => gus.filter((g) => i.gus.includes(g)).length;
  const list = all.filter((i) => (!gus.length || score(i)) && (!sex || !i.sex || i.sex === sex) && (!maxK || i.price <= maxK * 1000));
  return gus.length > 1 ? list.sort((a, b) => score(b) - score(a)) : list;
}
