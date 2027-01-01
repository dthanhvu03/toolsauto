import type { Metadata, Viewport } from "next";
import { Be_Vietnam_Pro } from "next/font/google";
import { Analytics } from "@/components/Analytics";
import { TabBar } from "@/components/AppShell";
import { CashbackSheet } from "@/components/CashbackSheet";
import { InstallHint } from "@/components/Install";
import { Resume } from "@/components/Resume";
import { SettingsSheet } from "@/components/SettingsSheet";
import { Footer, Header, SubTabs } from "@/components/Shell";
import { loginConfig } from "@/lib/login-config";
import { SITE_NAME, SITE_URL } from "@/lib/site";
import "./globals.css";
import "./desktop.css";

const font = Be_Vietnam_Pro({ subsets: ["latin", "vietnamese"], weight: ["400", "600", "700", "800"], display: "swap" });

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: `${SITE_NAME}: deal Shopee, TikTok Shop kèm hoàn tiền`, template: `%s · ${SITE_NAME}` },
  description: "Deal đồ gia dụng giá thấp nhất 30 ngày trên Shopee, TikTok Shop. Mua có hoàn tiền.",
  openGraph: { siteName: SITE_NAME, locale: "vi_VN", type: "website" },
  applicationName: SITE_NAME,
  appleWebApp: { capable: true, title: "Mộc Deal", statusBarStyle: "default" },
  formatDetection: { telephone: false },
};

export const viewport: Viewport = { themeColor: "#0b2a3a", width: "device-width", initialScale: 1, viewportFit: "cover" };

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const { googleClientId, telegramBot, telegramBotId } = await loginConfig();
  return (
    <html lang="vi" className={font.className}>
      <body>
        <a className="skip" href="#noi-dung">Bỏ qua menu</a>
        <Header />
        <SubTabs />
        <div id="noi-dung">{children}</div>
        <Footer />
        <InstallHint />
        <TabBar />
        <CashbackSheet googleClientId={googleClientId} telegramBot={telegramBot} telegramBotId={telegramBotId} />
        <SettingsSheet />
        <Resume />
        <Analytics id={process.env.SITE_GA4_ID ?? ""} />
      </body>
    </html>
  );
}
