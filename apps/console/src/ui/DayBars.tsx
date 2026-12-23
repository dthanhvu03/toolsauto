import { useState } from "react";
import { Collapsible } from "@ark-ui/react/collapsible";
import { ChevronDown } from "lucide-react";

export type DayBar = { day: string; value: number; note: string };

const shortDay = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;

/**
 * Cột theo ngày, một chuỗi số, một màu. Rê chuột hoặc chạm vào cột để đọc ngày đó;
 * bảng số bên dưới cho người không đọc được biểu đồ.
 */
export function DayBars({ rows, format, unit }: { rows: DayBar[]; format: (n: number) => string; unit: string }) {
  const [at, setAt] = useState<number | null>(null);
  const max = Math.max(1, ...rows.map((r) => r.value));
  const shown = at != null ? rows[at] : null;
  const wide = rows.length <= 31;

  return (
    <div>
      <p className="min-h-6 text-[14px]" aria-live="polite">
        {shown ? (
          <>
            <b>{shortDay(shown.day)}</b>: {unit} <b className="tnum">{format(shown.value)}</b> · {shown.note}
          </>
        ) : (
          <span className="text-muted">Rê chuột hoặc chạm vào một cột để xem ngày đó. Cột cao nhất: {format(max)}.</span>
        )}
      </p>
      <div className="mt-2 flex h-40 items-end border-b border-line" style={{ gap: wide ? 4 : 2 }} onMouseLeave={() => setAt(null)}>
        {rows.map((r, i) => (
          <button
            key={r.day}
            type="button"
            onMouseEnter={() => setAt(i)}
            onFocus={() => setAt(i)}
            onClick={() => setAt(i)}
            aria-label={`${shortDay(r.day)}: ${unit} ${format(r.value)}, ${r.note}`}
            className="group flex h-full min-w-0 flex-1 items-end rounded-t-[4px] focus-visible:outline-offset-0"
          >
            <span
              className={`block w-full rounded-t-[4px] ${at === i ? "bg-leaf-deep" : "bg-leaf"} ${r.value ? "" : "!bg-line"}`}
              style={{ height: r.value ? `max(3px, ${(r.value / max) * 100}%)` : 2 }}
            />
          </button>
        ))}
      </div>
      <div className="mt-1.5 flex justify-between text-[12.5px] text-muted">
        <span>{rows[0] ? shortDay(rows[0].day) : ""}</span>
        <span>{rows.length > 1 ? shortDay(rows[rows.length - 1].day) : ""}</span>
      </div>

      <Collapsible.Root lazyMount unmountOnExit className="mt-3">
        <Collapsible.Trigger className="group inline-flex min-h-9 items-center gap-1.5 rounded-lg px-2 text-[14px] font-bold text-water hover:bg-water-soft">
          Xem dạng bảng <ChevronDown size={16} aria-hidden className="transition-transform group-data-[state=open]:rotate-180" />
        </Collapsible.Trigger>
        <Collapsible.Content>
          <div className="mt-2 max-h-72 overflow-y-auto rounded-xl border border-line">
            <table className="w-full text-left text-[14px]">
              <thead className="sticky top-0 bg-soft text-[12.5px] font-extrabold uppercase tracking-[0.05em] text-muted">
                <tr><th className="px-3 py-2">Ngày</th><th className="px-3 py-2 text-right">{unit}</th><th className="px-3 py-2">Ghi chú</th></tr>
              </thead>
              <tbody>
                {[...rows].reverse().filter((r) => r.value).map((r) => (
                  <tr key={r.day} className="border-t border-line">
                    <td className="px-3 py-1.5">{shortDay(r.day)}</td>
                    <td className="tnum px-3 py-1.5 text-right font-bold">{format(r.value)}</td>
                    <td className="px-3 py-1.5 text-muted">{r.note}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Collapsible.Content>
      </Collapsible.Root>
    </div>
  );
}
