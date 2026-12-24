import { useId, type TextareaHTMLAttributes } from "react";
import { cn } from "@/lib/cn";

type Props = TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string; hideLabel?: boolean; mono?: boolean };

/** Ô nhập nhiều dòng có nhãn. Cùng kiểu với `Field`. */
export function Area({ label, hideLabel, mono, className, id, ...rest }: Props) {
  const auto = useId();
  return (
    <div className="min-w-0">
      <label htmlFor={id ?? auto} className={hideLabel ? "sr-only" : "mb-1.5 block text-[13.5px] font-bold text-navy-2"}>{label}</label>
      <textarea id={id ?? auto} className={cn("min-h-24 w-full rounded-xl border border-line bg-paper px-3.5 py-2.5 text-[16px] placeholder:text-[#7c978d] hover:border-leaf disabled:opacity-55", mono && "font-mono text-[14px]", className)} {...rest} />
    </div>
  );
}
