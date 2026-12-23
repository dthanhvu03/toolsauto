import { CircleAlert, CircleCheck, Clock } from "lucide-react";
import { cn } from "@/lib/cn";
import { vnd, whenIso } from "@/lib/time";
import { Badge } from "./Badge";

export type Batch = {
  id: number; kind: string; kind_label: string; status: string; status_label: string; total: number; expires_at: string;
  items: { id: number; amount: number; label?: string }[];
  results: { id: number; amount: number; ok: boolean; note: string; label?: string }[];
};

export const BATCH_LIVE = ["queued", "pending", "running"];

/** Một lô việc đụng tới tiền: web tạo, chủ bot bấm duyệt trên Telegram thì bot mới ghi sổ. */
export function BatchCard({ b, bot = "Cashbot" }: { b: Batch; bot?: string }) {
  const live = BATCH_LIVE.includes(b.status);
  const money = b.kind === "pay" || b.kind === "reject";
  return (
    <div className={cn("rounded-2xl border px-5 py-3.5", live ? "border-[#ecd58b] bg-warn-soft" : "border-line bg-card")} role="status">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {live ? <Clock size={18} className="text-warn" aria-hidden /> : null}
        <b>Lô #{b.id}</b>
        <span className="text-[14.5px]">
          {b.kind_label} · {money ? <>{b.items.length} yêu cầu · <b className="tnum">{vnd(b.total)}</b></> : `${b.items.length} việc`}
        </span>
        <Badge tone={live ? "warn" : b.status === "done" ? "leaf" : "quiet"} className="ml-auto">{b.status_label}</Badge>
      </div>
      {!money && !b.results.length ? <ul className="mt-1.5 list-disc pl-5 text-[14px]">{b.items.map((i) => <li key={i.id}>{i.label}</li>)}</ul> : null}
      {b.status === "pending" ? (
        <p className="mt-1.5 text-[14.5px] text-warn">
          {bot} đã nhắn anh trên Telegram. Mở chat riêng với {bot} và bấm <b>Duyệt cả lô</b> thì bot mới ghi sổ. Hết hạn lúc {whenIso(b.expires_at)}.
        </p>
      ) : null}
      {b.results.length ? (
        <ul className="mt-2 space-y-0.5 text-[14px]">
          {b.results.map((r) => (
            <li key={r.id} className={cn("flex items-start gap-1.5", r.ok ? "text-leaf-deep" : "text-danger")}>
              {r.ok ? <CircleCheck size={15} className="mt-0.5 shrink-0" aria-hidden /> : <CircleAlert size={15} className="mt-0.5 shrink-0" aria-hidden />}
              <span className="wrap-anywhere">{r.ok ? "Xong" : "Chưa được"} · {r.label ?? `yêu cầu #${r.id} · ${vnd(r.amount)}`} · {r.note}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
