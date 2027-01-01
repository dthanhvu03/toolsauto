import type { Metadata } from "next";
import { BadgeCheck, CalendarDays, Clock } from "lucide-react";
import Link from "next/link";
import { TermsAccept } from "@/components/TermsAccept";
import { TermsDoc } from "@/components/TermsDoc";
import { WalletClosed } from "@/components/WalletClosed";
import { blocks, minutes } from "@/lib/terms";
import { day, wallet, type Terms } from "@/lib/wallet";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Điều khoản hoàn tiền", robots: { index: false, follow: false } };

// Văn bản đã công bố nhắc lệnh của bot («/hotro»): giữ nguyên chữ, trên web thành link tới trang tương ứng.
const PAGES: Record<string, string> = { hotro: "/vi/ho-tro", donhang: "/vi/don-hang", vi: "/vi/rut-tien", dieukien: "/vi/dieu-khoan", hang: "/vi/hang", moiban: "/vi/moi-ban" };
const linked = (html: string) => html.replace(/(^|[\s(>«])\/(hotro|donhang|vi|dieukien|hang|moiban)(?![\w/])/g, (_, before, cmd) => `${before}<a href="${PAGES[cmd]}">/${cmd}</a>`);

export default async function TermsPage() {
  const t = await wallet<Terms>("terms");
  if (!t) return <WalletClosed />;
  if (t.version === null) return <section className="panel"><h2>Điều khoản đang được cập nhật</h2><p className="hint">Bạn xem cách hoàn tiền hoạt động ở <Link href="/hoan-tien"><b>trang Hoàn tiền</b></Link>.</p></section>;
  return (
    <>
      <header className="td-top"><h1 className="h1">{t.title}</h1>
        <p className="td-meta"><span>Phiên bản {t.version}</span>{t.from ? <span><CalendarDays size={15} aria-hidden="true" />Hiệu lực từ {day(t.from)}</span> : null}
          <span><Clock size={15} aria-hidden="true" />Khoảng {minutes(t.sections.map((s) => s.html).join(" "))} phút đọc</span>
          {t.accepted_at ? <span className="ok"><BadgeCheck size={15} aria-hidden="true" />Đã đồng ý ngày {day(t.accepted_at)}</span> : null}</p></header>
      <TermsDoc sections={t.sections.map((s) => { const html = linked(s.html); return { ...s, html, blocks: blocks(html) }; })} />
      {t.accepted_at ? null : <TermsAccept id={t.id} version={t.version} />}
      <p className="hint">Có chỗ chưa rõ? <Link href="/vi/ho-tro" prefetch={false}><b>Nhắn hỗ trợ</b></Link>.</p>
    </>
  );
}
