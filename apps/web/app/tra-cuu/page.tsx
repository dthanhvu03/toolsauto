import type { Metadata } from "next";
import { Band, BotButton, Rules } from "@/components/Info";
import { Lookup } from "@/components/Lookup";
import { getInfo } from "@/lib/api";

export const revalidate = 600;
const TITLE = "Tra cứu đơn hoàn tiền";
const LEAD = "Xem đơn đang ở bước nào và bước tiếp theo là gì.";
// Mỗi người một mã: không đưa trang vào Google (như trang Python).
export const metadata: Metadata = { title: TITLE, description: LEAD, robots: { index: false }, alternates: { canonical: "/tra-cuu" } };

export default async function LookupPage() {
  const info = await getInfo();
  return (
    <main>
      <Band eyebrow="Tra cứu" title={TITLE} lead={LEAD} />
      <div className="wrap page narrow info">
        <Lookup />
        <Rules title="Lấy mã ở đâu" rows={[
          "Gõ /tracuu trong bot Telegram, hoặc mở chi tiết một đơn trong mục Đơn hàng (Telegram và Zalo).",
          "Không tra được bằng mã đơn Shopee, vì người khác có thể biết mã đó.",
          "Ai có mã tra cứu đều xem được trạng thái món, nên bạn giữ riêng nhé.",
        ]} />
        <BotButton href={info?.links.lookup ?? ""} label="Lấy mã trong bot" />
      </div>
    </main>
  );
}
