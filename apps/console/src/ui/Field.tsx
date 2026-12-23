import { forwardRef, useId, type InputHTMLAttributes } from "react";
import { Search } from "lucide-react";
import { cn } from "@/lib/cn";

type Props = InputHTMLAttributes<HTMLInputElement> & { label: string; hideLabel?: boolean; search?: boolean; wrapClass?: string };

/** Ô nhập có nhãn. Cỡ chữ 16px để iPhone không tự phóng to khi chạm. */
export const Field = forwardRef<HTMLInputElement, Props>(function Field({ label, hideLabel, search, wrapClass, className, id, ...rest }, ref) {
  const auto = useId();
  const inputId = id ?? auto;
  return (
    <div className={cn("min-w-0", wrapClass)}>
      <label htmlFor={inputId} className={hideLabel ? "sr-only" : "mb-1.5 block text-[13.5px] font-bold text-navy-2"}>
        {label}
      </label>
      <div className="relative">
        {search ? <Search size={18} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-muted" aria-hidden /> : null}
        <input
          ref={ref}
          id={inputId}
          className={cn(
            "min-h-11 w-full rounded-xl border border-line bg-paper px-3.5 text-[16px] placeholder:text-[#7c978d] hover:border-leaf",
            search && "pl-11",
            className,
          )}
          {...rest}
        />
      </div>
    </div>
  );
});
