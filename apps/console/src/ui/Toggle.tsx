import type { ReactNode } from "react";
import { Switch } from "@ark-ui/react/switch";

/** Công tắc bật / tắt có tên và một dòng giải thích (Ark Switch). */
export function Toggle({ checked, onChange, disabled, title, children }: { checked: boolean; onChange: (on: boolean) => void; disabled?: boolean; title: string; children?: ReactNode }) {
  return (
    <Switch.Root checked={checked} disabled={disabled} onCheckedChange={(d) => onChange(d.checked)} className="flex min-h-11 cursor-pointer items-start gap-3.5 data-[disabled]:cursor-wait data-[disabled]:opacity-60">
      <Switch.Control className="mt-0.5 flex h-7 w-12 shrink-0 items-center rounded-full bg-[#b9d3c6] p-0.5 transition-colors data-[state=checked]:bg-leaf data-[focus-visible]:outline data-[focus-visible]:outline-2 data-[focus-visible]:outline-offset-2 data-[focus-visible]:outline-water">
        <Switch.Thumb className="h-6 w-6 rounded-full bg-white shadow transition-transform data-[state=checked]:translate-x-5" />
      </Switch.Control>
      <span className="min-w-0">
        <Switch.Label className="block text-[15px] font-extrabold">{title} <span className="font-bold text-muted">· {checked ? "đang bật" : "đang tắt"}</span></Switch.Label>
        {children ? <span className="mt-0.5 block text-[13.5px] text-muted">{children}</span> : null}
      </span>
      <Switch.HiddenInput />
    </Switch.Root>
  );
}
