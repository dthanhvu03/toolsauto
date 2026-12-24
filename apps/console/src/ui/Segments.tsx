import { SegmentGroup } from "@ark-ui/react/segment-group";
import { cn } from "@/lib/cn";
import { num } from "@/lib/time";
import { Pick } from "./Pick";

export type Segment = { value: string; label: string; count?: number };

/** Dải dài hơn bề ngang điện thoại thì các mục cuối bị khuất, không ai biết là có: đổi sang ô chọn. */
const tooWide = (items: Segment[]) => items.reduce((w, i) => w + 20 + 7.3 * (i.label.length + (i.count === undefined ? 0 : String(i.count).length + 1)), 0) > 290;
/** Ô chọn (Ark Select) không nhận giá trị rỗng, mà «Tất cả» thường là rỗng. */
const ALL = "__tat_ca";

/** Dải lọc một chọn (Ark SegmentGroup). */
export function Segments({ label, items, value, onChange }: { label: string; items: Segment[]; value: string; onChange: (v: string) => void }) {
  const wide = tooWide(items);
  return (<>
    {wide ? (
      <Pick
        label={label}
        hideLabel
        className="w-full sm:hidden"
        value={value || ALL}
        onChange={(v) => v && onChange(v === ALL ? "" : v)}
        options={items.map((i) => ({ value: i.value || ALL, label: i.count === undefined ? i.label : `${i.label} (${num(i.count)})` }))}
      />
    ) : null}
    <SegmentGroup.Root
      value={value}
      onValueChange={(d) => onChange(d.value ?? "")}
      aria-label={label}
      className={cn("max-w-full gap-1 overflow-x-auto rounded-xl bg-soft p-1", wide ? "hidden sm:flex" : "flex w-full sm:w-auto")}
    >
      {items.map((item) => (
        <SegmentGroup.Item
          key={item.value}
          value={item.value}
          className="flex min-h-10 flex-1 shrink-0 cursor-pointer items-center justify-center whitespace-nowrap sm:min-h-9 sm:flex-none gap-1.5 rounded-lg px-2 text-[13.5px] sm:px-3 sm:text-[14px] font-bold text-muted data-[state=checked]:bg-navy data-[state=checked]:text-white"
        >
          <SegmentGroup.ItemText>{item.label}</SegmentGroup.ItemText>
          {item.count !== undefined ? <span className="tnum text-[12.5px] opacity-80">{num(item.count)}</span> : null}
          <SegmentGroup.ItemControl />
          <SegmentGroup.ItemHiddenInput />
        </SegmentGroup.Item>
      ))}
    </SegmentGroup.Root>
  </>);
}
