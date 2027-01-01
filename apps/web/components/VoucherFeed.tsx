// Khu mã giảm giá riêng của /ma-giam-gia: mã tốt nhất lúc này, rồi các kệ mã 24 giờ qua. Báo đẩy mở thẳng `#ma-moi`.
import type { Shelf, Ticket } from "@/lib/vouchers";
import { LiveRefresh } from "./LiveRefresh";
import { VoucherAlertToggle } from "./VoucherAlertToggle";
import { VoucherTop } from "./VoucherCard";
import { VoucherList } from "./VoucherList";
import { VoucherPrompt } from "./VoucherPrompt";

export function VoucherFeed({ tickets, shelves, best, now, pushKey, stamp }: { stamp: string; tickets: Ticket[]; shelves: Shelf[]; best: Ticket[]; now: number; pushKey: string }) {
  return (
    <section className="vfeed" id="ma-moi" aria-label="Mã giảm giá 24 giờ qua">
      <LiveRefresh stamp={stamp} />
      {best.length ? <VoucherTop tickets={best} now={now} /> : null}
      <VoucherList tickets={tickets} shelves={shelves} now={now} />
      {pushKey ? <><VoucherAlertToggle vapidKey={pushKey} /><VoucherPrompt vapidKey={pushKey} /></> : null}
    </section>
  );
}
