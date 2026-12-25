import { Check } from "lucide-react";
import { payoutStep } from "@/lib/wallet-text";

const STEPS = ["Đã gửi", "Kiểm tra", "Chuyển khoản", "Đã nhận"];

/** Yêu cầu rút đang ở bước nào. */
export function PayoutSteps({ status }: { status: string }) {
  const now = payoutStep(status);
  return <ol className="ps">{STEPS.map((s, i) => <li key={s} className={i < now ? "done" : i === now ? "now" : ""} aria-current={i === now ? "step" : undefined}><i aria-hidden="true">{i < now ? <Check size={14} strokeWidth={3} /> : i + 1}</i>{s}</li>)}</ol>;
}
