// Đường đi của một đơn hoàn tiền, ba chặng. Tên bước và thời gian chờ lấy từ máy chủ (cùng chữ với trang tra cứu);
// ở đây chỉ thêm hình và một câu ngắn. Điện thoại: dọc; máy tính: một hàng ngang.
import { BadgeCheck, Clock, Landmark, Link2, MousePointerClick, PackageCheck, ShieldCheck, Wallet, type LucideIcon } from "lucide-react";
import type { Info } from "@/lib/api";

const STEP: Record<string, [LucideIcon, string]> = {
  created: [Link2, "Mở link rồi đặt hàng luôn."],
  clicked: [MousePointerClick, "Đặt xong, chờ sàn báo đơn về."],
  recorded: [PackageCheck, "Nhận hàng, không trả hàng."],
  waiting: [ShieldCheck, "Đơn đã hoàn thành."],
  approved: [BadgeCheck, "Tiền sắp cộng vào ví."],
  wallet: [Wallet, ""],
  withdrawn: [Landmark, "Tiền về tài khoản của bạn."],
};
const PHASES = [
  { name: "Đặt hàng", keys: ["created", "clicked"] },
  { name: "Chờ sàn xác nhận", keys: ["recorded", "waiting", "approved"] },
  { name: "Nhận tiền", keys: ["wallet", "withdrawn"] },
];

export function OrderSteps({ statuses, min }: { statuses: Info["statuses"]; min: string }) {
  const by = new Map(statuses.map((s) => [s.key, s]));
  let n = 0;
  return (
    <ol className="os">{PHASES.map((p) => (
      <li key={p.name} className="os-phase">
        <h3>{p.name}</h3>
        <ol>{p.keys.flatMap((k) => {
          const s = by.get(k);
          if (!s) return [];
          const [I, hint] = STEP[k];
          n += 1;
          return [
            <li key={k}>
              <i className="os-ic"><I size={22} aria-hidden="true" /><em>{n}</em></i>
              <div><b>{s.label}</b><span>{k === "wallet" ? `Rút được từ ${min}.` : hint}</span>
                {s.eta ? <small><Clock size={13} aria-hidden="true" />{s.eta.replace(/(\d)–(\d)/g, "$1\u2060–\u2060$2")}</small> : null}</div>
            </li>];
        })}</ol>
      </li>))}</ol>
  );
}
