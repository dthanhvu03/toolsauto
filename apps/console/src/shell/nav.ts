import type { LucideIcon } from "lucide-react";
import {
  CalendarClock,
  Clapperboard,
  Coins,
  Database,
  Download,
  Film,
  Home,
  KeyRound,
  Layers,
  Link2,
  MessageCircle,
  ScrollText,
  Send,
  Server,
  Settings,
  Shapes,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Users,
  Wallet,
  Mic,
  Scale,
  ReceiptText,
  HandCoins,
  TrendingUp, Percent, BellRing, Store, Tags, WalletCards, LifeBuoy, ArrowLeftRight
} from "lucide-react";

export type NavItem = {
  /** Đường dẫn trong trang mới (sau /console). */
  to: string;
  label: string;
  icon: LucideIcon;
  /** Một câu nói màn này để làm gì. */
  about: string;
  /** Màn chưa dựng lại ở trang mới: đường dẫn bản đang dùng. */
  old?: string;
};

export type NavGroup = { label: string; items: NavItem[] };

/** Menu theo dòng việc: lấy video → dựng → đăng → nội dung → khách & tiền → hệ thống. */
export const NAV: NavGroup[] = [
  { label: "", items: [{ to: "/", label: "Tổng quan", icon: Home, about: "Việc cần xem hôm nay và tình hình từng kênh." }] },
  {
    label: "Nguồn & kho video",
    items: [
      { to: "/nguon-video", label: "Nguồn video", icon: Link2, about: "Các kênh TikTok, YouTube… mà tool tự quét video về." },
      { to: "/kho-video", label: "Kho video", icon: Film, about: "Mọi video đã lấy về và đang ở bước nào." },
    ],
  },
  {
    label: "Dựng video",
    items: [
      { to: "/du-an-dung", label: "Dự án dựng", icon: Clapperboard, about: "Video tự dựng từ kịch bản.", old: "/app/go/studio" },
      { to: "/phim-tai-lieu", label: "Phim tài liệu từ audio", icon: Mic, about: "Dựng phim từ file tiếng có sẵn.", old: "/app/go/studio-doc" },
      { to: "/lay-tiktok", label: "Lấy video từ TikTok", icon: Download, about: "Tải video TikTok về làm nguyên liệu.", old: "/app/go/studio-tiktok" },
      { to: "/nguyen-lieu", label: "Nguyên liệu dựng", icon: Layers, about: "Hình, nhạc, cảnh quay dùng khi dựng.", old: "/app/go/studio-assets" },
      { to: "/mau-dung", label: "Kênh & mẫu dựng", icon: SlidersHorizontal, about: "Kiểu dựng riêng của từng kênh.", old: "/app/go/studio-setup" },
    ],
  },
  {
    label: "Đăng bài",
    items: [
      { to: "/lich-dang", label: "Lịch đăng", icon: CalendarClock, about: "Bài đã xếp lịch, đã đăng và bài lỗi." },
      { to: "/kenh-buffer", label: "Kênh & key Buffer", icon: KeyRound, about: "Key Buffer, giờ đăng và ngôn ngữ từng kênh." },
    ],
  },
  {
    label: "Nội dung & AI",
    items: [
      { to: "/prompt-ai", label: "Prompt AI", icon: Sparkles, about: "Lời dặn AI khi viết caption.", old: "/app/go/ai-studio" },
      { to: "/tu-khoa-cam", label: "Từ khoá cấm", icon: ShieldAlert, about: "Từ không được xuất hiện trong bài đăng.", old: "/app/go/compliance" },
    ],
  },
  {
    label: "Khách & doanh thu",
    items: [
      { to: "/threads", label: "Threads kéo khách", icon: MessageCircle, about: "Bài và tin nhắn Threads tìm khách cho bot." },
      { to: "/khach-bot", label: "Khách các bot", icon: Users, about: "Khách của Cashbot và AI Store." },
      { to: "/cashbot-doanh-thu", label: "Doanh thu hoa hồng Cashbot", icon: TrendingUp, about: "Hoa hồng sàn tính, chia khách bao nhiêu, mình giữ bao nhiêu." },
      { to: "/cashbot-don", label: "Hoa hồng từng đơn", icon: ReceiptText, about: "Hoa hồng sàn báo cho từng đơn và các đơn có cảnh báo." },
      { to: "/cashbot-vi", label: "Ví khách & rút tiền", icon: HandCoins, about: "Ví từng khách Cashbot và yêu cầu rút đang chờ chuyển." },
      { to: "/cashbot-doi-soat", label: "Đối soát tiền sàn trả", icon: Scale, about: "Từng đợt Shopee, TikTok chuyển hoa hồng và tiền thật về tài khoản." },
      { to: "/cashbot-ti-le", label: "Tỉ lệ chia hoa hồng", icon: Percent, about: "Khách nhận bao nhiêu phần trăm hoa hồng, để dành bao nhiêu cho phí và thuế." },
      { to: "/cashbot-nhac-khach", label: "Nhắc khách & deal", icon: BellRing, about: "Tin Cashbot chủ động nhắn khách: nhắc sale, deal hời, tin giới thiệu." },
      { to: "/store-doanh-thu", label: "Doanh thu & lãi AI Store", icon: Store, about: "AI Store bán được bao nhiêu, vốn bao nhiêu, lãi bao nhiêu." },
      { to: "/store-gia-ban", label: "Giá bán & hàng", icon: Tags, about: "Giá vốn, giá bán, mức tăng giá và mở / ngưng bán từng món AI Store." },
      { to: "/store-nap-vi", label: "Nạp ví & chỉnh ví", icon: WalletCards, about: "Mã nạp ví AI Store đang chờ và việc cộng, trừ ví khách bằng tay." },
      { to: "/ho-tro-khach", label: "Hỗ trợ khách", icon: LifeBuoy, about: "Yêu cầu hỗ trợ khách gửi qua Cashbot: trả lời và đổi trạng thái." },
      { to: "/so-tien", label: "Sổ tiền ra vào", icon: ArrowLeftRight, about: "Từng lần tiền thật vào hoặc ra của Cashbot và AI Store." },
      { to: "/tien-bot", label: "Tiền hai bot (bản cũ)", icon: Wallet, about: "Thu, chi, lãi của hai bot.", old: "/app/go/bots-finance" },
      { to: "/hoan-tien", label: "Hoàn tiền Cashbot", icon: Coins, about: "Đơn và khoản hoàn tiền Shopee.", old: "/cashback" },
    ],
  },
  {
    label: "Hệ thống",
    items: [
      { to: "/nhat-ky", label: "Nhật ký", icon: ScrollText, about: "Việc tool đã làm và lỗi gặp phải." },
      { to: "/cai-dat", label: "Cài đặt", icon: Settings, about: "Các thông số vận hành." },
      { to: "/may-chu", label: "Máy chủ", icon: Server, about: "Dịch vụ đang chạy, ổ đĩa, lệnh bảo trì.", old: "/app/go/syspanel" },
      { to: "/loai-du-lieu", label: "Loại dữ liệu", icon: Shapes, about: "Khai báo các loại bản ghi.", old: "/app/go/doctype" },
      { to: "/co-so-du-lieu", label: "Cơ sở dữ liệu", icon: Database, about: "Xem bảng dữ liệu gốc.", old: "/app/go/database" },
      { to: "/tin-bao", label: "Tin báo Telegram", icon: Send, about: "Tin tool gửi cho chủ bot.", old: "/app/go/telegram" },
    ],
  },
];

export const ALL_ITEMS: NavItem[] = NAV.flatMap((g) => g.items);
