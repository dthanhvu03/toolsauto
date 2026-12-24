import { ArrowDown, ArrowUp, Plus, X } from "lucide-react";
import { DEFAULT_TABS, MAX_TABS } from "@/lib/useTabs";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Drawer } from "@/ui/Drawer";
import { ALL_ITEMS, NAV } from "./nav";

const ICON_BTN = "grid h-11 w-11 shrink-0 place-items-center rounded-xl text-navy-2 hover:bg-soft disabled:opacity-30";

/** Chọn màn nào nằm ở thanh dưới của điện thoại và thứ tự của chúng. Bấm là lưu ngay. */
export function TabEditor({ open, onClose, tabs, onChange }: { open: boolean; onClose: () => void; tabs: string[]; onChange: (tabs: string[]) => void }) {
  const full = tabs.length >= MAX_TABS;
  const move = (i: number, by: number) => {
    const next = [...tabs];
    [next[i], next[i + by]] = [next[i + by], next[i]];
    onChange(next);
  };
  return (
    <Drawer open={open} onClose={onClose} title="Sửa thanh dưới">
      <Card>
        <CardHead title={`Đang ở thanh dưới (${tabs.length}/${MAX_TABS})`} hint="Trên cùng là nút ngoài cùng bên trái. Nút «Tất cả» luôn có." />
        <ul>
          {tabs.map((to, i) => {
            const item = ALL_ITEMS.find((x) => x.to === to)!;
            return (
              <li key={to} className="flex items-center gap-1 border-t border-line py-1.5 pl-5 pr-2">
                <item.icon size={19} aria-hidden className="mr-2 shrink-0 text-leaf" />
                <span className="min-w-0 flex-1 font-bold">{item.label}</span>
                <button type="button" className={ICON_BTN} disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Đưa ${item.label} lên trước`}><ArrowUp size={19} aria-hidden /></button>
                <button type="button" className={ICON_BTN} disabled={i === tabs.length - 1} onClick={() => move(i, 1)} aria-label={`Đưa ${item.label} ra sau`}><ArrowDown size={19} aria-hidden /></button>
                <button type="button" className={ICON_BTN} disabled={tabs.length === 1} onClick={() => onChange(tabs.filter((t) => t !== to))} aria-label={`Bỏ ${item.label} khỏi thanh dưới`}><X size={19} aria-hidden /></button>
              </li>
            );
          })}
        </ul>
      </Card>

      <Card>
        <CardHead title="Thêm màn khác" hint={full ? `Đủ ${MAX_TABS} màn rồi. Bấm × ở trên để bỏ bớt một màn trước.` : "Bấm vào màn anh muốn đưa xuống thanh dưới."} />
        {NAV.map((g) => {
          const rest = g.items.filter((i) => !tabs.includes(i.to));
          return rest.length ? (
            <div key={g.label || "top"} className="border-t border-line py-2">
              {g.label ? <p className="px-5 py-1 text-[13px] font-bold text-muted">{g.label}</p> : null}
              {rest.map((item) => (
                <button key={item.to} type="button" disabled={full} onClick={() => onChange([...tabs, item.to])} aria-label={`Thêm ${item.label}`} className="flex min-h-11 w-full items-center gap-3 px-5 text-left font-semibold hover:bg-soft disabled:opacity-45">
                  <item.icon size={19} aria-hidden className="shrink-0 text-navy-2" />
                  <span className="min-w-0 flex-1">{item.label}</span>
                  <Plus size={19} aria-hidden className="shrink-0 text-leaf" />
                </button>
              ))}
            </div>
          ) : null;
        })}
      </Card>

      <div className="grid gap-2">
        <Button onClick={onClose}>Xong</Button>
        <Button tone="ghost" onClick={() => onChange(DEFAULT_TABS)}>Về như ban đầu</Button>
      </div>
    </Drawer>
  );
}
