// PLAN-240: khu «Voucher hôm nay»: bài kênh ZT báo mã tách thành vé voucher (mức giảm, điều kiện, nút Lưu mã).
import { toTickets, type VoucherPost } from "@/lib/vouchers";
import { Icon } from "./Icon";
import { LiveRefresh } from "./LiveRefresh";
import { VoucherAlertToggle } from "./VoucherAlertToggle";
import { VoucherList } from "./VoucherList";
import { VoucherPrompt } from "./VoucherPrompt";

export function VoucherFeed({ items, pushKey }: { items: VoucherPost[]; pushKey: string }) {
  const now = Date.now();
  const tickets = items.flatMap(toTickets);
  return (
    <section className="vfeed" id="ma-moi" aria-labelledby="ma-moi-h">
      <div className="vfeed-head">
        <h2 id="ma-moi-h">Voucher hôm nay</h2>
        <span className="vlive"><i aria-hidden />Cập nhật trực tiếp</span>
      </div>
      <LiveRefresh />
      <p className="vtrust-line"><Icon name="shield" size={15} /><span><b>{tickets.length} mã</b> trong 24 giờ · link Shopee chính thức · miễn phí</span></p>
      {pushKey ? <><VoucherAlertToggle vapidKey={pushKey} /><VoucherPrompt vapidKey={pushKey} /></> : null}
      {tickets.length ? <VoucherList tickets={tickets} now={now} />
        : <p className="hint">Chưa có mã mới trong 24 giờ qua. Bật báo mã để máy báo ngay khi có mã.</p>}
      <div className="vnote"><Icon name="shield" size={18} />
        <p><b>Muốn được hoàn tiền:</b> lưu mã xong, dán link món vào <a href="/vi">ví web</a> rồi mua bằng link vừa tạo. Món đã có trong giỏ thì
          xoá đi, mở lại bằng link đó. Dùng mã thì tiền hoàn tính trên giá sau giảm.</p></div>
    </section>
  );
}
