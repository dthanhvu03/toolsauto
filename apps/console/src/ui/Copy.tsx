import { Clipboard } from "@ark-ui/react/clipboard";
import { Check, Copy as CopyIcon } from "lucide-react";

/** Nút chép một giá trị (Ark Clipboard). `what` nói rõ đang chép gì cho trình đọc màn hình. */
export function Copy({ value, what }: { value: string; what: string }) {
  return (
    <Clipboard.Root value={value} timeout={1500} className="inline-flex">
      <Clipboard.Trigger className="inline-flex min-h-9 items-center gap-1 rounded-lg px-2 text-[13px] font-bold text-water hover:bg-water-soft" aria-label={`Chép ${what}`}>
        <Clipboard.Indicator copied={<><Check size={14} aria-hidden /> Đã chép</>}>
          <span className="inline-flex items-center gap-1"><CopyIcon size={14} aria-hidden /> Chép</span>
        </Clipboard.Indicator>
      </Clipboard.Trigger>
    </Clipboard.Root>
  );
}
