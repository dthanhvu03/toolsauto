// Ảnh vuông của món AI Store (PLAN-276): nguồn hàng không cho ảnh, nên in tên món, nhóm và hạn bảo hành. Dùng cho JSON-LD,
// ảnh chia sẻ và trang món. Không để giá: giá đổi mà ảnh thì được giữ lâu.
import { readFile } from "node:fs/promises";
import path from "node:path";
import { ImageResponse } from "next/og";
import { findAiItem } from "@/lib/api";
import { plainName } from "@/lib/product-ld";

export const dynamic = "force-static"; // vẽ ở lần gọi đầu rồi giữ lại, không vẽ sẵn cả trăm ảnh lúc build
export const generateStaticParams = () => [];

const SIZE = 1200;
const font = (weight: string) => readFile(path.join(process.cwd(), "assets", `BeVietnamPro-${weight}.ttf`));
let fonts: Promise<[Buffer, Buffer]> | null = null;

export async function GET(_: Request, { params }: { params: Promise<{ slug: string }> }) {
  const found = await findAiItem((await params).slug);
  const name = found ? plainName(found.item.name) : "";
  if (!found || !name) return new Response("Không có ảnh món này", { status: 404 });
  fonts ??= Promise.all([font("ExtraBold"), font("SemiBold")]);
  const [bold, semi] = await fonts.catch((err) => { fonts = null; throw err; });
  const warranty = plainName(found.item.warranty);
  return new ImageResponse(
    <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "space-between", padding: 96,
      background: "linear-gradient(145deg, #0d3b66 0%, #0f6b5c 100%)", color: "#fff", fontFamily: "BVP", fontWeight: 600 }}>
      <div style={{ display: "flex" }}>
        <div style={{ display: "flex", padding: "18px 36px", borderRadius: 999, background: "#d3f3e3", color: "#0d3b66", fontSize: 44 }}>{plainName(found.group.label)}</div>
      </div>
      <div style={{ display: "flex", fontWeight: 800, lineHeight: 1.18, letterSpacing: "-0.02em", fontSize: name.length > 70 ? 76 : name.length > 40 ? 92 : 116 }}>{name}</div>
      <div style={{ display: "flex", fontSize: 48, color: "#d3f3e3" }}>{warranty ? `Bảo hành: ${warranty}` : ""}</div>
    </div>,
    { width: SIZE, height: SIZE, headers: { "cache-control": "public, max-age=86400" },
      fonts: [{ name: "BVP", data: bold, weight: 800, style: "normal" }, { name: "BVP", data: semi, weight: 600, style: "normal" }] },
  );
}
