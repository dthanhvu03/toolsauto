// «Đổi bộ khác» (OutfitList): chỉ nhận mã món đã phối và lượt đổi, không nhận tên / ảnh từ trình duyệt.
import type { NextRequest } from "next/server";
import { getOutfits } from "@/lib/outfit";

export async function GET(request: NextRequest) {
  const q = request.nextUrl.searchParams, key = q.get("mon") ?? "", turn = Number(q.get("lan"));
  if (!/^[st]\d{5,25}$/.test(key) || !Number.isInteger(turn) || turn < 1 || turn > 12) return Response.json({ sets: [] }, { status: 400 });
  return Response.json({ sets: (await getOutfits({ key }, turn)) ?? [] }, { headers: { "cache-control": "public, max-age=300", "x-robots-tag": "noindex" } });
}
