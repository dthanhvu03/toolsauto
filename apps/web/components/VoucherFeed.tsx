// PLAN-240: khu «Tất cả mã 24 giờ»: bài kênh ZT báo mã tách thành vé voucher (mức giảm, điều kiện, nút Lưu mã).
import type { Ticket } from "@/lib/vouchers";
import { Icon } from "./Icon";
import { LiveRefresh } from "./LiveRefresh";
import { VoucherAlertToggle } from "./VoucherAlertToggle";
import { VoucherList } from "./VoucherList";
import { VoucherPrompt } from "./VoucherPrompt";

export function VoucherFeed({ tickets, top, now, pushKey }: { tickets: Ticket[]; top: string[]; now: number; pushKey: string }) {
  return (
    <section className="vfeed" id="ma-moi" aria-labelledby="ma-moi-h">
      <div className="vfeed-head">
        <h2 id="ma-moi-h">Tất cả mã 24 giờ</h2>
        <span className="vlive"><i aria-hidden />Cập nhật trực tiếp</span>
      </div>
      <LiveRefresh />
      <p className="vtrust-line"><Icon name="shield" size={15} /><span><b>{tickets.length} mã</b> trong 24 giờ · link Shopee chính thức · miễn phí</span></p>
      {tickets.length ? <VoucherList tickets={tickets} now={now} top={top} />
        : <p className="hint">Chưa có mã mới trong 24 giờ qua. Bật báo mã để máy báo ngay khi có mã.</p>}
      {pushKey ? <><VoucherAlertToggle vapidKey={pushKey} /><VoucherPrompt vapidKey={pushKey} /></> : null}
    </section>
  );
}
