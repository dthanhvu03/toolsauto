// Dữ liệu các trang ví (Rút tiền, Đơn hàng, Mời bạn, Hạng, Hỗ trợ, Điều khoản), lấy từ kênh web của bot cashback (cashback/web_wallet.py).
import { redirect } from "next/navigation";
import { channel, session } from "./account";

export type Withdraw = {
  enabled: boolean; withdrawable: number; pending: number; paid: number; min_withdraw: number; amount: number; blocked: string | null;
  bank: { code: string; name: string; tail: string; owner: string } | null; wait_until: string | null;
  limits: { once: number; day: number; month: number } | null; banks: { code: string; name: string }[];
  history: { amount: number; status: string; open: boolean; bank: string; note: string; at: string }[];
};
export type Order = {
  id: string; code: string; date: string; cashback: number | null; link_code: string; title: string; status: "bad" | "in_wallet" | "waiting";
  steps: { state: "done" | "wait" | "stop" | "later"; text: string }[];
};
export type Orders = { stats: { total: number; waiting: number; approved: number; ineligible: number; estimated: number; in_wallet: number }; page: number; per: number; orders: Order[] };
export type SupportTicket = {
  id: number; category: string; message: string; status: string; status_label: string; closed: boolean; resolution: string; at: string;
  talk: { mine: boolean; text: string; at: string }[];
};
export type Support = { categories: { code: string; label: string }[]; max: number; tickets: SupportTicket[] };
export type Terms = { version: null } | { version: string; id: number; title: string; from: string | null; accepted_at: string | null; sections: { key: string; label: string; html: string }[] };
export type Invite = { enabled: false; code?: undefined } | {
  enabled: true; code: string; link: string; telegram: string; invited: number; waiting: number; in_wallet: number; percent: number; months: number; joined: boolean; can_join: boolean;
};
export type Rank = { enabled: false } | {
  enabled: true; rank: string; orders: number; cashback: number; window: string; next: string | null; need_orders: number; need_vnd: number;
  keep_orders: number; keep_vnd: number; protected_until: string | null; tiers: { code: string; label: string; orders: number; vnd: number }[];
};

const PATHS = { withdraw: "rut-tien", orders: "don-hang", invite: "moi-ban", rank: "hang", support: "ho-tro", terms: "dieu-khoan" } as const;

/** Chưa đăng nhập thì về /vi (trang đó hiện khung đăng nhập, xong quay lại đây). null: kênh web đang tắt hoặc lỗi. */
export async function wallet<T>(name: keyof typeof PATHS, page = 1): Promise<T | null> {
  const token = await session();
  const back = `/vi?toi=/vi/${PATHS[name]}`;
  if (!token) redirect(back);
  const res = await channel("GET", `/wallet/${name}?page=${page}`, undefined, token);
  if (res.status === 401) redirect(back);
  return res.status === 200 ? (res.data as T) : null;
}

/** «2026-12-25T05:00:00Z» → «25/12/2026» giờ Việt Nam. */
export const day = (iso: string | null) => (iso && !Number.isNaN(Date.parse(iso))
  ? new Date(iso).toLocaleDateString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit", year: "numeric" }) : "");
