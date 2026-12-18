// PLAN-240: khu «Mã mới 24 giờ»: đúng các bài kênh ZT báo mã đã đăng (chữ + link Shopee đã gắn affiliate).
import type { Part, VoucherPost } from "@/lib/vouchers";
import { Icon } from "./Icon";
import { LiveRefresh } from "./LiveRefresh";
import { VoucherAlertToggle } from "./VoucherAlertToggle";

const SHORT = 6; // dòng hiện sẵn mỗi bài
const FIRST = 6; // bài hiện sẵn
const clock = new Intl.DateTimeFormat("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit" });
const dayOf = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh" });

function when(at: string, now: Date): string {
  const d = new Date(at);
  return dayOf.format(d) === dayOf.format(now) ? clock.format(d) : `${clock.format(d)} hôm qua`;
}

function Line({ parts }: { parts: Part[] }) {
  if (!parts.length) return <br />;
  return <p>{parts.map((p, i) => p.href
    ? <a key={i} href={p.href} target="_blank" rel="nofollow sponsored noopener">{p.t}</a>
    : <span key={i}>{p.t}</span>)}</p>;
}

function Post({ it, now }: { it: VoucherPost; now: Date }) {
  return (
    <li className="vpost">
      <time dateTime={it.at}>{when(it.at, now)}</time>
      <div className="vpost-body">
        {it.lines.slice(0, SHORT).map((l, i) => <Line key={i} parts={l} />)}
        {it.lines.length > SHORT ? (
          <details><summary>Xem thêm</summary>{it.lines.slice(SHORT).map((l, i) => <Line key={i} parts={l} />)}</details>
        ) : null}
      </div>
      {it.buttons.map((b) => (
        <a key={b.url} className="btn soft vpost-btn" href={b.url} target="_blank" rel="nofollow sponsored noopener">
          <Icon name="tag" size={16} />Lưu mã trên Shopee</a>
      ))}
    </li>
  );
}

export function VoucherFeed({ items, pushKey }: { items: VoucherPost[]; pushKey: string }) {
  const now = new Date();
  return (
    <section className="panel vfeed" id="ma-moi" aria-labelledby="ma-moi-h">
      <div className="vfeed-head"><h2 id="ma-moi-h">Mã mới 24 giờ</h2><span className="fine">Cập nhật liên tục từ kênh ZT báo mã</span></div>
      <LiveRefresh />
      {pushKey ? <VoucherAlertToggle vapidKey={pushKey} /> : null}
      {items.length ? (
        <>
          <ol className="vfeed-list">{items.slice(0, FIRST).map((it) => <Post key={it.id} it={it} now={now} />)}</ol>
          {items.length > FIRST ? (
            <details className="vfeed-more"><summary>Xem thêm {items.length - FIRST} bài cũ hơn</summary>
              <ol className="vfeed-list">{items.slice(FIRST).map((it) => <Post key={it.id} it={it} now={now} />)}</ol></details>
          ) : null}
        </>
      ) : <p className="hint">Chưa có mã mới trong 24 giờ qua. Bật báo mã để máy báo khi có mã.</p>}
      <p className="fine">Lưu mã xong, dán link món vào bot để mua có hoàn tiền. Món đã có trong giỏ: xoá đi rồi mở lại bằng link của bot.
        Dùng mã thì số hoàn tính trên giá sau giảm.</p>
    </section>
  );
}
