import type { Metadata } from "next";
import { SupportForm, TicketReply } from "@/components/SupportForm";
import { WalletClosed } from "@/components/WalletClosed";
import { day, wallet, type Support, type SupportTicket } from "@/lib/wallet";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Hỗ trợ ví hoàn tiền", robots: { index: false, follow: false } };

function Ticket({ t, max, open }: { t: SupportTicket; max: number; open: boolean }) {
  return (
    <li><details className="vo" open={open}>
      <summary><span className="o-name">#{t.id} · {t.category}</span><span className={`o-st ${t.closed ? "done" : "waiting"}`}>{t.status_label}</span><small>{day(t.at)}</small></summary>
      <div className="talk">
        <p className="mine">{t.message}</p>
        {t.talk.map((m, i) => <p key={i} className={m.mine ? "mine" : "shop"}>{m.mine ? null : <b>Shop</b>}{m.text}</p>)}
        {t.resolution ? <p className="shop"><b>Kết luận</b>{t.resolution}</p> : null}
      </div>
      {t.closed ? null : <TicketReply id={t.id} max={max} />}
    </details></li>
  );
}

export default async function SupportPage({ searchParams }: { searchParams: Promise<{ loai?: string; ma?: string }> }) {
  const [{ loai, ma }, data] = await Promise.all([searchParams, wallet<Support>("support")]);
  if (!data) return <WalletClosed />;
  const pick = data.categories.some((c) => c.code === loai) ? String(loai) : "";
  const code = typeof ma === "string" && /^[0-9A-Za-z]{4,20}$/.test(ma) ? ma : "";
  const first = data.tickets.find((t) => !t.closed)?.id;
  return (
    <>
      <h1 className="h1">Hỗ trợ</h1>
      <div className="vs-two">
        <section className="panel vs-col"><SupportForm key={`${pick}-${code}`} categories={data.categories} max={data.max} pick={pick} code={code} /></section>
        <section className="panel vs-col"><h2>Yêu cầu của bạn</h2>
          {data.tickets.length ? <ul className="orders flat">{data.tickets.map((t) => <Ticket key={t.id} t={t} max={data.max} open={t.id === first} />)}</ul>
            : <p className="hint">Chưa có yêu cầu nào. Gửi xong, câu trả lời của shop hiện ở đây.</p>}
        </section>
      </div>
    </>
  );
}
