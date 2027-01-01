import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AiLinks } from "@/pages/AiLinks";
import { BannedWords } from "@/pages/BannedWords";
import { BotUsers } from "@/pages/BotUsers";
import { BufferKeys } from "@/pages/BufferKeys";
import { CashbotOrders } from "@/pages/CashbotOrders";
import { CashbotRevenue } from "@/pages/CashbotRevenue";
import { CashbotCustomers } from "@/pages/CashbotCustomers";
import { CashbotEngage } from "@/pages/CashbotEngage";
import { CashbotShare } from "@/pages/CashbotShare";
import { CashbotSettlement } from "@/pages/CashbotSettlement";
import { CashbotWallets } from "@/pages/CashbotWallets";
import { Logs } from "@/pages/Logs";
import { DatabaseBrowser } from "@/pages/DatabaseBrowser";
import { Machine } from "@/pages/Machine";
import { MoneyLedger } from "@/pages/MoneyLedger";
import { Overview } from "@/pages/Overview";
import { Prompts } from "@/pages/Prompts";
import { Schedule } from "@/pages/Schedule";
import { Settings } from "@/pages/Settings";
import { Sources } from "@/pages/Sources";
import { StorePrices } from "@/pages/StorePrices";
import { StoreRevenue } from "@/pages/StoreRevenue";
import { StoreWallets } from "@/pages/StoreWallets";
import { Support } from "@/pages/Support";
import { TelegramGuide } from "@/pages/TelegramGuide";
import { Threads } from "@/pages/Threads";
import { DocRecordPage, DocRecords } from "@/pages/doctype/Records";
import { DocTypeBuilder, DocTypes } from "@/pages/doctype/Types";
import { StudioAssets } from "@/pages/studio/Assets";
import { StudioBoard } from "@/pages/studio/Board";
import { StudioDoc } from "@/pages/studio/Doc";
import { StudioEditor } from "@/pages/studio/Editor";
import { StudioRemake } from "@/pages/studio/Remake";
import { StudioSetup } from "@/pages/studio/SetupPage";
import { StudioTiktok } from "@/pages/studio/Tiktok";
import { Videos } from "@/pages/Videos";
import { Shell } from "@/shell/Shell";
import { Toasts } from "@/ui/toast";

const client = new QueryClient({ defaultOptions: { queries: { staleTime: 15_000, retry: 1, refetchOnWindowFocus: true } } });

export function App() {
  return (
    <QueryClientProvider client={client}>
      <BrowserRouter basename="/console">
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<Overview />} />
            <Route path="nguon-video" element={<Sources />} />
            <Route path="kho-video" element={<Videos />} />
            <Route path="lich-dang" element={<Schedule />} />
            <Route path="nhat-ky" element={<Logs />} />
            <Route path="kenh-buffer" element={<BufferKeys />} />
            <Route path="cai-dat" element={<Settings />} />
            <Route path="threads" element={<Threads />} />
            <Route path="khach-bot" element={<BotUsers />} />
            <Route path="cashbot-doanh-thu" element={<CashbotRevenue />} />
            <Route path="cashbot-vi" element={<CashbotWallets />} />
            <Route path="cashbot-don" element={<CashbotOrders />} />
            <Route path="cashbot-doi-soat" element={<CashbotSettlement />} />
            <Route path="cashbot-ti-le" element={<CashbotShare />} />
            <Route path="cashbot-nhac-khach" element={<CashbotEngage />} />
            <Route path="store-doanh-thu" element={<StoreRevenue />} />
            <Route path="store-gia-ban" element={<StorePrices />} />
            <Route path="store-nap-vi" element={<StoreWallets />} />
            <Route path="ho-tro-khach" element={<Support />} />
            <Route path="so-tien" element={<MoneyLedger />} />
            <Route path="prompt-ai" element={<Prompts />} />
            <Route path="ket-noi-ai" element={<AiLinks />} />
            <Route path="tu-khoa-cam" element={<BannedWords />} />
            <Route path="co-so-du-lieu" element={<DatabaseBrowser />} />
            <Route path="may-chu" element={<Machine />} />
            <Route path="lenh-telegram" element={<TelegramGuide />} />
            <Route path="tin-bao" element={<Navigate to="/lenh-telegram" replace />} />
            <Route path="du-an-dung" element={<StudioBoard />} />
            <Route path="du-an-dung/:id" element={<StudioEditor />} />
            <Route path="phim-tai-lieu" element={<StudioDoc />} />
            <Route path="tao-lai-muse" element={<StudioRemake />} />
            <Route path="lay-tiktok" element={<StudioTiktok />} />
            <Route path="nguyen-lieu" element={<StudioAssets />} />
            <Route path="mau-dung" element={<StudioSetup />} />
            <Route path="cashbot-khach" element={<CashbotCustomers />} />
            <Route path="loai-du-lieu" element={<DocTypes />} />
            <Route path="loai-du-lieu/tao-moi" element={<DocTypeBuilder />} />
            <Route path="loai-du-lieu/:name" element={<DocTypeBuilder />} />
            <Route path="loai-du-lieu/:name/ban-ghi" element={<DocRecords />} />
            <Route path="loai-du-lieu/:name/ban-ghi/them" element={<DocRecordPage />} />
            <Route path="loai-du-lieu/:name/ban-ghi/:record" element={<DocRecordPage />} />
            <Route path="hoan-tien" element={<Navigate to="/cashbot-khach" replace />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
      <Toasts />
    </QueryClientProvider>
  );
}
