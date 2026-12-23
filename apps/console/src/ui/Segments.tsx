import { SegmentGroup } from "@ark-ui/react/segment-group";
import { num } from "@/lib/time";

export type Segment = { value: string; label: string; count?: number };

/** Dải lọc một chọn (Ark SegmentGroup). Cuộn ngang trên điện thoại thay vì xuống dòng lộn xộn. */
export function Segments({ label, items, value, onChange }: { label: string; items: Segment[]; value: string; onChange: (v: string) => void }) {
  return (
    <SegmentGroup.Root
      value={value}
      onValueChange={(d) => onChange(d.value ?? "")}
      aria-label={label}
      className="flex max-w-full gap-1 overflow-x-auto rounded-xl bg-soft p-1"
    >
      {items.map((item) => (
        <SegmentGroup.Item
          key={item.value}
          value={item.value}
          className="flex min-h-9 shrink-0 cursor-pointer items-center gap-1.5 rounded-lg px-3 text-[14px] font-bold text-muted data-[state=checked]:bg-navy data-[state=checked]:text-white"
        >
          <SegmentGroup.ItemText>{item.label}</SegmentGroup.ItemText>
          {item.count !== undefined ? <span className="tnum text-[12.5px] opacity-80">{num(item.count)}</span> : null}
          <SegmentGroup.ItemControl />
          <SegmentGroup.ItemHiddenInput />
        </SegmentGroup.Item>
      ))}
    </SegmentGroup.Root>
  );
}
