import type { Metadata } from "next";
import Link from "next/link";
import { Icon } from "@/components/Icon";
import { TermsAccept } from "@/components/TermsAccept";
import { WalletClosed } from "@/components/WalletClosed";
import { day, wallet, type Terms } from "@/lib/wallet";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Điều khoản hoàn tiền", robots: { index: false, follow: false } };

// Văn bản đã công bố nhắc lệnh của bot («/hotro»): giữ nguyên chữ, trên web thành link tới trang tương ứng.
const PAGES: Record<string, string> = { hotro: "/vi/ho-tro", donhang: "/vi/don-hang", vi: "/vi/rut-tien", dieukien: "/vi/dieu-khoan" };
const linked = (html: string) => html.replace(/(^|[\s(>«])\/(hotro|donhang|vi|dieukien)(?![\w/])/g, (_, before, cmd) => `${before}<a href="${PAGES[cmd]}">/${cmd}</a>`);

export default async function TermsPage() {
  const t = await wallet<Terms>("terms");
  if (!t) return <WalletClosed />;
  if (t.version === null) return <section className="panel"><h2>Điều khoản đang được cập nhật</h2><p className="hint">Bạn xem cách hoàn tiền hoạt động ở <Link href="/hoan-tien"><b>trang Hoàn tiền</b></Link>.</p></section>;
  return (
    <>
      <div><h1 className="h1">{t.title}</h1><p className="hint">Phiên bản {t.version}{t.from ? `, hiệu lực từ ${day(t.from)}` : ""}</p></div>
      {t.accepted_at ? <p className="vi-alert"><Icon name="check" /><span>Bạn đã đồng ý phiên bản này ngày {day(t.accepted_at)}.</span></p> : null}
      <div className="terms">{t.sections.map((s, i) => (
        <details key={s.key} id={s.key} open={i === 0}><summary>{s.label}</summary><div className="terms-text" dangerouslySetInnerHTML={{ __html: linked(s.html) }} /></details>
      ))}</div>
      {t.accepted_at ? null : <TermsAccept id={t.id} />}
      <p className="hint">Có chỗ chưa rõ? <Link href="/vi/ho-tro" prefetch={false}><b>Nhắn hỗ trợ</b></Link>.</p>
    </>
  );
}
