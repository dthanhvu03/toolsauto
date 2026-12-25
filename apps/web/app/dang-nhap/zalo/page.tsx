import type { Metadata } from "next";
import { ZaloLogin } from "@/components/ZaloLogin";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Vào ví bằng Zalo", robots: { index: false, follow: false } };
type Props = { searchParams: Promise<{ t?: string }> };

export default async function ZaloPage({ searchParams }: Props) {
  const { t = "" } = await searchParams;
  const token = /^[A-Za-z0-9_-]{16,64}$/.test(t) ? t : "";
  return (
    <main className="login-split">
      <section className="band"><div className="wrap band-row">
        <span className="eyebrow">Ví hoàn tiền</span>
        <h1>Vào ví <em>bằng Zalo</em></h1>
        <p>Bấm nút bên dưới để mở đúng ví của bạn trong bot Zalo.</p>
      </div></section>
      <div className="wrap page narrow"><section className="panel login-card">
        {token ? <ZaloLogin token={token} /> : <p className="hint bad">Link chưa đúng. Gõ «web» trong bot Zalo để lấy link mới.</p>}
      </section></div>
    </main>
  );
}
