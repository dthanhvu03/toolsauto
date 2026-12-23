import type { ReactNode } from "react";
import { Checkbox } from "@ark-ui/react/checkbox";
import { Check } from "lucide-react";
import { cn } from "@/lib/cn";

/** Ô đánh dấu (Ark Checkbox). Không có `children` thì phải có `label` để trình đọc màn hình đọc được. */
export function Tick({ checked, onChange, disabled, children, label, className }: { checked: boolean; onChange: (on: boolean) => void; disabled?: boolean; children?: ReactNode; label?: string; className?: string }) {
  return (
    <Checkbox.Root checked={checked} disabled={disabled} onCheckedChange={(d) => onChange(d.checked === true)} className={cn("inline-flex min-h-11 cursor-pointer items-center gap-2.5 data-[disabled]:cursor-not-allowed data-[disabled]:opacity-50", className)}>
      <Checkbox.Control className="grid h-6 w-6 shrink-0 place-items-center rounded-md border-2 border-[#8fb3a3] bg-card data-[state=checked]:border-leaf data-[state=checked]:bg-leaf data-[focus-visible]:outline data-[focus-visible]:outline-2 data-[focus-visible]:outline-offset-2 data-[focus-visible]:outline-water">
        <Checkbox.Indicator><Check size={16} strokeWidth={3} className="text-white" aria-hidden /></Checkbox.Indicator>
      </Checkbox.Control>
      {children ? <Checkbox.Label className="text-[14.5px] font-semibold">{children}</Checkbox.Label> : <Checkbox.Label className="sr-only">{label}</Checkbox.Label>}
      <Checkbox.HiddenInput />
    </Checkbox.Root>
  );
}
