import type { LucideIcon } from "lucide-react";
import {
  Database,
  Clapperboard,
  Coins,
  Download,
  Film,
  Home,
  Layers,
  KeyRound,
  Link2,
  MessageCircle,
  ListTodo,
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
} from "lucide-react";

export type NavItem = {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Trang ngoài SPA (Jinja / trang riêng) — mở bằng <a>, không qua React Router. */
  external?: boolean;
  end?: boolean;
};

export type NavGroup = {
  label: string;
  items: NavItem[];
};

/**
 * PLAN-265: một menu cho cả bảng điều khiển, chia theo dòng việc thật:
 * lấy video → dựng → đăng → nội dung AI → khách & doanh thu → hệ thống.
 * Hai khung Jinja còn lại (`templates/layouts/app.html`, `app_light.html`) dùng đúng nhóm và tên này;
 * sửa ở đây thì sửa cả hai nơi đó.
 */
export const NAV_GROUPS: NavGroup[] = [
  {
    label: "",
    items: [{ to: "/app", label: "Tổng quan", icon: Home, end: true }],
  },
  {
    label: "Nguồn & kho video",
    items: [
      { to: "/app/go/viral-sources", label: "Nguồn video", icon: Link2 },
      { to: "/app/go/viral", label: "Kho video", icon: Film },
    ],
  },
  {
    label: "Dựng video",
    items: [
      { to: "/app/go/studio", label: "Dự án dựng", icon: Clapperboard },
      { to: "/app/go/studio-doc", label: "Phim tài liệu từ audio", icon: Film },
      { to: "/app/go/studio-tiktok", label: "Lấy video từ TikTok", icon: Download },
      { to: "/app/go/studio-assets", label: "Nguyên liệu dựng", icon: Layers },
      { to: "/app/go/studio-setup", label: "Kênh & mẫu dựng", icon: SlidersHorizontal },
    ],
  },
  {
    label: "Đăng bài",
    items: [
      { to: "/app/go/jobs", label: "Lịch đăng", icon: ListTodo },
      { to: "/app/go/buffer-keys", label: "Kênh & key Buffer", icon: KeyRound },
    ],
  },
  {
    label: "Nội dung & AI",
    items: [
      { to: "/app/go/ai-studio", label: "Prompt AI", icon: Sparkles },
      { to: "/app/go/compliance", label: "Từ khoá cấm", icon: ShieldAlert },
    ],
  },
  {
    label: "Khách & doanh thu",
    items: [
      { to: "/app/go/threads-growth", label: "Threads kéo khách", icon: MessageCircle },
      { to: "/app/go/bot-users", label: "Khách các bot", icon: Users },
      { to: "/app/go/bots-finance", label: "Tiền hai bot", icon: Wallet },
      { to: "/cashback", label: "Hoàn tiền Cashbot", icon: Coins, external: true },
    ],
  },
  {
    label: "Hệ thống",
    items: [
      { to: "/app/go/logs", label: "Nhật ký", icon: ScrollText },
      { to: "/app/settings", label: "Cài đặt", icon: Settings },
      { to: "/app/go/syspanel", label: "Panel hệ thống", icon: Server },
      { to: "/app/go/doctype", label: "Loại dữ liệu", icon: Shapes },
      { to: "/app/go/database", label: "Cơ sở dữ liệu", icon: Database },
      { to: "/app/go/telegram", label: "Tin báo Telegram", icon: Send },
    ],
  },
];
