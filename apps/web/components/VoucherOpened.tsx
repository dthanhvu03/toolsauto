// Khách bấm thông báo đẩy (`/ma-giam-gia?bai=<mã bài>`): hiện đúng bài đó ở đầu trang, có ảnh và nút của từng mã / món.
import Link from "next/link";
import { pickTop, toCard, toTickets, type VoucherPost } from "@/lib/vouchers";
import { VoucherRow } from "./VoucherCard";

const MAX = 6;

export function VoucherOpened({ post, now }: { post: VoucherPost | undefined; now: number }) {
  if (!post) return (
    <section className="panel vopen-old" aria-label="Tin bạn vừa mở">
      <b>Tin bạn vừa mở đã cũ</b><p>Mã trong tin có thể đã hết lượt. Các mã mới nhất ở ngay bên dưới.</p>
    </section>
  );
  const all = toTickets(post);
  const lead = pickTop(all, undefined, 1);
  const rows = [...lead, ...all.filter((t) => !lead.includes(t))];
  const card = toCard(post);
  return (
    <section className="vopen" aria-labelledby="vopen-h">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {card.photo ? <img src={card.photo} alt="" /> : null}
      <div className="vopen-main">
        <h2 id="vopen-h">Tin bạn vừa mở</h2>
        {rows.length ? <ol className="vrs">{rows.slice(0, MAX).map((t) => <VoucherRow key={t.key} t={t} now={now} name={t.deal ? t.note : t.group} />)}</ol>
          : card.primary ? <a className="btn main" href={card.primary.url} target="_blank" rel="nofollow sponsored noopener">{card.primary.label}</a> : <p>{card.title}</p>}
        {rows.length > MAX ? <p className="vopen-more">Còn {rows.length - MAX} mục nữa của tin này trong các mã bên dưới.</p> : null}
        {rows.some((t) => t.deal) ? <p className="vopen-more">Muốn được hoàn tiền thì dán link món vào <Link href="/vi" prefetch={false}>Mua có hoàn</Link> trước khi đặt.</p> : null}
      </div>
    </section>
  );
}
