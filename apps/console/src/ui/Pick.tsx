import { useMemo } from "react";
import { Portal } from "@ark-ui/react/portal";
import { Select, createListCollection } from "@ark-ui/react/select";
import { Check, ChevronDown } from "lucide-react";
import { cn } from "@/lib/cn";

export type Option = { value: string; label: string; hint?: string };

type Props = {
  label: string;
  /** Ẩn nhãn khỏi mắt nhưng vẫn đọc được bằng trình đọc màn hình. */
  hideLabel?: boolean;
  options: Option[];
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  disabled?: boolean;
  className?: string;
};

/** Ô chọn một giá trị (Ark Select): có bàn phím, có nhãn. */
export function Pick({ label, hideLabel, options, value, onChange, placeholder = "Chọn…", disabled, className }: Props) {
  const collection = useMemo(() => createListCollection({ items: options }), [options]);
  return (
    <Select.Root
      collection={collection}
      value={value ? [value] : []}
      onValueChange={(d) => onChange(d.value[0] ?? "")}
      disabled={disabled}
      positioning={{ sameWidth: true }}
      lazyMount
      unmountOnExit
      className={cn("min-w-0", className)}
    >
      <Select.Label className={hideLabel ? "sr-only" : "mb-1.5 block text-[13.5px] font-bold text-navy-2"}>{label}</Select.Label>
      <Select.Control>
        <Select.Trigger className="flex min-h-11 w-full items-center justify-between gap-2 rounded-xl border border-line bg-paper px-3.5 text-left text-[15px] font-semibold hover:border-leaf disabled:opacity-55">
          <Select.ValueText placeholder={placeholder} className="truncate" />
          <ChevronDown size={18} className="shrink-0 text-muted" aria-hidden />
        </Select.Trigger>
      </Select.Control>
      <Portal>
        <Select.Positioner>
          <Select.Content className="z-50 max-h-72 overflow-y-auto rounded-xl border border-line bg-card p-1.5 shadow-pop outline-none">
            {collection.items.map((item) => (
              <Select.Item
                key={item.value}
                item={item}
                className="flex min-h-10 cursor-pointer items-center justify-between gap-3 rounded-lg px-3 py-2 text-[14.5px] data-[highlighted]:bg-leaf-soft data-[state=checked]:font-bold"
              >
                <span className="min-w-0">
                  <Select.ItemText>{item.label}</Select.ItemText>
                  {item.hint ? <span className="block text-[12.5px] font-normal text-muted">{item.hint}</span> : null}
                </span>
                <Select.ItemIndicator>
                  <Check size={16} className="text-leaf" aria-hidden />
                </Select.ItemIndicator>
              </Select.Item>
            ))}
          </Select.Content>
        </Select.Positioner>
      </Portal>
      <Select.HiddenSelect />
    </Select.Root>
  );
}
