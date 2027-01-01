import type { LucideIcon } from "lucide-react";
import {
  CalendarClock,
  Clapperboard,
  Target,
  Database,
  Download,
  Film,
  Home,
  KeyRound,
  Layers,
  Link2,
  MessageCircle,
  PlugZap,
  ScrollText,
  Send,
  Server,
  Settings,
  Shapes,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Users,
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
  /** Tên ngắn cho thanh dưới điện thoại; không có thì dùng label. */
  short?: string;
  icon: LucideIcon;
  /** Một câu nói màn này để làm gì. */
  about: string;
};

export type NavGroup = { label: string; items: NavItem[] };

/** Menu theo dòng việc: lấy video → dựng → đăng → nội dung → khách, từng bot → hệ thống. */
export const NAV: NavGroup[] = [
  { label: "", items: [{ to: "/", label: "Tổng quan", icon: Home, about: "Việc cần xem hôm nay và tình hình từng kênh." }] },
  {
    label: "Nguồn & kho video",
    items: [
      { to: "/nguon-video", label: "Nguồn video", short: "Nguồn", icon: Link2, about: "Các kênh TikTok, YouTube… mà tool tự quét video về." },
      { to: "/kho-video", label: "Kho video", icon: Film, about: "Mọi video đã lấy về và đang ở bước nào." },
    ],
  },
  {
    label: "Dựng video",
    items: [
      { to: "/du-an-dung", label: "Dự án dựng", short: "Dự án", icon: Clapperboard, about: "Video đang dựng, chờ duyệt và đã đăng." },
      { to: "/tao-lai-muse", label: "Tạo lại bằng Muse", short: "Muse video", icon: Sparkles, about: "Video mẫu thành video mới, nhân vật mới." },
      { to: "/phim-tai-lieu", label: "Phim tài liệu từ audio", short: "Làm phim", icon: Mic, about: "Dựng phim từ file tiếng có sẵn." },
      { to: "/lay-tiktok", label: "Lấy video từ TikTok", short: "Lấy TikTok", icon: Download, about: "Tải video TikTok về làm nguyên liệu." },
      { to: "/nguyen-lieu", label: "Nguyên liệu dựng", short: "Tư liệu", icon: Layers, about: "Hình, nhạc, cảnh quay dùng khi dựng." },
      { to: "/mau-dung", label: "Kênh & mẫu dựng", short: "Mẫu dựng", icon: SlidersHorizontal, about: "Kiểu dựng riêng của từng kênh." },
    ],
  },
  {
    label: "Đăng bài",
    items: [
      { to: "/lich-dang", label: "Lịch đăng", icon: CalendarClock, about: "Bài đã xếp lịch, đã đăng và bài lỗi." },
      { to: "/kenh-buffer", label: "Kênh & key Buffer", short: "Buffer", icon: KeyRound, about: "Key Buffer, giờ đăng, ngôn ngữ và link món từng kênh." },
    ],
  },
  {
    label: "Nội dung & AI",
    items: [
      { to: "/prompt-ai", label: "Prompt AI", icon: Sparkles, about: "Lời dặn AI khi viết caption và bài đăng." },
      { to: "/ket-noi-ai", label: "Kết nối AI", icon: PlugZap, about: "Cổng AI 9Router, khoá và đăng nhập Gemini." },
      { to: "/tu-khoa-cam", label: "Từ khoá cấm", short: "Từ cấm", icon: ShieldAlert, about: "Từ không được xuất hiện trong bài đăng." },
    ],
  },
  {
    label: "Khách chung",
    items: [
      { to: "/threads", label: "Threads kéo khách", short: "Threads", icon: MessageCircle, about: "Bài và tin nhắn Threads tìm khách cho bot." },
      { to: "/khach-bot", label: "Khách các bot", short: "Khách", icon: Users, about: "Khách của Cashbot và AI Store." },
      { to: "/so-tien", label: "Sổ tiền ra vào", short: "Sổ tiền", icon: ArrowLeftRight, about: "Từng lần tiền thật vào hoặc ra của Cashbot và AI Store." },
    ],
  },
  {
    label: "Cashbot",
    items: [
      { to: "/cashbot-vi", label: "Ví khách & rút tiền", short: "Rút tiền", icon: HandCoins, about: "Ví từng khách Cashbot và yêu cầu rút đang chờ chuyển." },
      { to: "/ho-tro-khach", label: "Hỗ trợ khách", short: "Hỗ trợ", icon: LifeBuoy, about: "Yêu cầu hỗ trợ khách gửi qua Cashbot: trả lời và đổi trạng thái." },
      { to: "/cashbot-doanh-thu", label: "Doanh thu hoa hồng", short: "Hoa hồng", icon: TrendingUp, about: "Hoa hồng sàn tính, chia khách bao nhiêu, mình giữ bao nhiêu." },
      { to: "/cashbot-don", label: "Hoa hồng từng đơn", short: "Từng đơn", icon: ReceiptText, about: "Hoa hồng sàn báo cho từng đơn và các đơn có cảnh báo." },
      { to: "/cashbot-doi-soat", label: "Đối soát tiền sàn trả", short: "Đối soát", icon: Scale, about: "Từng đợt Shopee, TikTok chuyển hoa hồng và tiền thật về tài khoản." },
      { to: "/cashbot-ti-le", label: "Tỉ lệ chia hoa hồng", short: "Tỉ lệ chia", icon: Percent, about: "Khách nhận bao nhiêu phần trăm hoa hồng, để dành bao nhiêu cho phí và thuế." },
      { to: "/cashbot-nhac-khach", label: "Nhắc khách & deal", short: "Nhắc sale", icon: BellRing, about: "Tin Cashbot chủ động nhắn khách: nhắc sale, deal hời, tin giới thiệu." },
      { to: "/cashbot-khach", label: "Khách & mục tiêu", short: "Mục tiêu", icon: Target, about: "Mục tiêu tháng, khách mua và quay lại thế nào, tra khách hoặc mã đơn." },
    ],
  },
  {
    label: "AI Store",
    items: [
      { to: "/store-doanh-thu", label: "Doanh thu & lãi", short: "Lãi Store", icon: Store, about: "AI Store bán được bao nhiêu, vốn bao nhiêu, lãi bao nhiêu." },
      { to: "/store-gia-ban", label: "Giá bán & hàng", short: "Giá bán", icon: Tags, about: "Giá vốn, giá bán, mức tăng giá và mở / ngưng bán từng món AI Store." },
      { to: "/store-nap-vi", label: "Nạp ví & chỉnh ví", short: "Nạp ví", icon: WalletCards, about: "Khách nào đang giữ tiền trong ví AI Store, mã nạp đang chờ, cộng trừ ví bằng tay." },
    ],
  },
  {
    label: "Hệ thống",
    items: [
      { to: "/nhat-ky", label: "Nhật ký", icon: ScrollText, about: "Lỗi và log từng tiến trình, lần đổi cài đặt." },
      { to: "/cai-dat", label: "Cài đặt", icon: Settings, about: "Các thông số vận hành." },
      { to: "/may-chu", label: "Máy chủ", icon: Server, about: "Sức khoẻ máy, tiến trình bật tắt được, hàng chờ đăng bài." },
      { to: "/loai-du-lieu", label: "Loại dữ liệu", short: "Loại DL", icon: Shapes, about: "Khai báo các loại bản ghi." },
      { to: "/co-so-du-lieu", label: "Cơ sở dữ liệu", short: "Dữ liệu", icon: Database, about: "Xem bảng dữ liệu gốc, chạy câu lệnh SQL." },
      { to: "/lenh-telegram", label: "Lệnh bot Telegram", short: "Telegram", icon: Send, about: "Bảng tra lệnh và nút của bot Telegram điều khiển tool." },
    ],
  },
];

export const ALL_ITEMS: NavItem[] = NAV.flatMap((g) => g.items);
