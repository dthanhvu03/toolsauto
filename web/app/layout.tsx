import type { Metadata, Viewport } from "next";
import { Be_Vietnam_Pro } from "next/font/google";
import { Analytics } from "@/components/Analytics";
import { Footer, Header } from "@/components/Shell";
import { SITE_NAME, SITE_URL } from "@/lib/site";
import "./globals.css";

const font = Be_Vietnam_Pro({ subsets: ["latin", "vietnamese"], weight: ["400", "500", "600", "700", "800", "900"], display: "swap" });

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: `${SITE_NAME}: deal đồ gia dụng kèm hoàn tiền`, template: `%s · ${SITE_NAME}` },
  description: "Deal đồ gia dụng giá thấp nhất 30 ngày trên Shopee, TikTok Shop. Mua thẳng hoặc mua có hoàn tiền.",
  openGraph: { siteName: SITE_NAME, locale: "vi_VN", type: "website" },
  alternates: { canonical: "/" },
};

export const viewport: Viewport = { themeColor: "#0b2a3a", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi" className={font.className}>
      <body>
        <a className="skip" href="#noi-dung">Bỏ qua menu</a>
        <Header />
        <div id="noi-dung">{children}</div>
        <Footer />
        <Analytics id={process.env.SITE_GA4_ID ?? ""} />
      </body>
    </html>
  );
}
