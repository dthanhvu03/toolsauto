// PLAN-240: ảnh bài mã (WebP nhỏ bot giữ lại từ kênh ZT báo mã). Chỉ máy chủ Next gọi kênh web kèm khoá chung.
const URL_ = process.env.WEB_CHANNEL_URL || "http://127.0.0.1:8093";
const SECRET = process.env.WEB_CHANNEL_SECRET || "";

export async function GET(_req: Request, { params }: { params: Promise<{ id: string }> }): Promise<Response> {
  const { id } = await params;
  if (!SECRET || !/^\d{1,12}$/.test(id)) return new Response(null, { status: 404 });
  const res = await fetch(`${URL_}/voucher-photo/${id}`, { headers: { "x-web-secret": SECRET }, cache: "no-store",
    signal: AbortSignal.timeout(5000) }).catch(() => null);
  if (!res?.ok) return new Response(null, { status: 404, headers: { "cache-control": "public, max-age=300" } });
  return new Response(res.body, { headers: { "content-type": "image/webp", "cache-control": "public, max-age=86400, immutable",
    "x-robots-tag": "noindex" } });
}
