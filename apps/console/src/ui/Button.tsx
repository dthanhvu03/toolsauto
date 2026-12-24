import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/cn";

type Tone = "leaf" | "navy" | "soft" | "ghost" | "danger";
type Props = ButtonHTMLAttributes<HTMLButtonElement> & { tone?: Tone; size?: "md" | "sm"; busy?: boolean };

const TONE: Record<Tone, string> = {
  leaf: "bg-leaf text-white hover:bg-leaf-deep",
  navy: "bg-navy text-white hover:bg-navy-2",
  soft: "bg-leaf-soft text-leaf-deep hover:bg-[#c2e8d3]",
  ghost: "text-navy-2 hover:bg-soft",
  danger: "bg-danger-soft text-danger hover:bg-[#f6cfd1]",
};

/** Nút bấm chuẩn. Cao tối thiểu 44px ở cỡ thường để bấm vừa ngón tay. */
export const Button = forwardRef<HTMLButtonElement, Props>(function Button(
  { tone = "leaf", size = "md", busy, className, children, disabled, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={cn(
        "inline-flex max-w-full shrink-0 items-center justify-center gap-2 rounded-xl text-center sm:whitespace-nowrap font-bold transition-colors",
        "disabled:cursor-not-allowed disabled:opacity-55",
        size === "md" ? "min-h-11 px-4 text-[15px]" : "min-h-10 px-3 text-[13.5px] sm:min-h-9 sm:text-[13px]",
        TONE[tone],
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
});
