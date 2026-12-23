// PLAN-252: mục «Phối với món này» dưới kết quả kiểm tra. Tải riêng (Suspense) nên giá và tiền hoàn không phải chờ.
import { headers } from "next/headers";
import { getOutfits, type OutfitItem } from "@/lib/outfit";
import { shopeeThumb } from "@/lib/img";
import { OutfitList } from "./OutfitList";

export async function Outfits({ item }: { item: OutfitItem }) {
  const sets = await getOutfits(item, 0, (await headers()).get("cf-connecting-ip") ?? "");
  return sets ? <OutfitList id={item.key} price={item.price} image={item.image ? shopeeThumb(item.image) : ""} start={sets} /> : null;
}
