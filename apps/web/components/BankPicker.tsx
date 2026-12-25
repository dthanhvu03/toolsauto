"use client";
// Chọn ngân hàng: gõ vài chữ là lọc, không cần dấu (Ark UI Combobox).
import { Combobox, createListCollection } from "@ark-ui/react/combobox";
import { Portal } from "@ark-ui/react/portal";
import { Check, ChevronDown } from "lucide-react";
import { useMemo, useState } from "react";

export type Bank = { code: string; name: string };
const plain = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/gi, "d").toLowerCase().replace(/\s+/g, "");
// Tên tiếng Việt khách hay gõ thay cho tên viết tắt.
const ALSO: Record<string, string> = { VCB: "ngoaithuong", TCB: "kythuong", MB: "quandoi", ACB: "achau", VPB: "thinhvuong", BIDV: "dautuphattrien", CTG: "congthuong",
  TPB: "tienphong", STB: "saigonthuongtin", VIB: "quocte", HDB: "phattrien", MSB: "hanghai", OCB: "phuongdong", SHB: "saigonhanoi", AGR: "nongnghiep", SEAB: "dongnama",
  EIB: "xuatnhapkhau", LPB: "locphatbuudienlienviet", NCB: "quocdan", BVB: "banviet" };
/** Khớp từ đầu tên hoặc đầu mã lên trước, rồi khớp giữa tên; -1: không khớp. */
function rank(b: Bank, q: string): number {
  const name = plain(b.name), code = b.code.toLowerCase();
  if (!q) return 1;
  if (code === q) return 0;
  if (name.startsWith(q) || code.startsWith(q) || (ALSO[b.code] ?? "").startsWith(q)) return 1;
  return name.includes(q) || (q.length > 2 && (ALSO[b.code] ?? "").includes(q)) ? 2 : -1;
}
export const Badge = ({ code }: { code: string }) => <span className="bk" aria-hidden="true">{code.slice(0, 5)}</span>;

export function BankPicker({ banks, value, onPick }: { banks: Bank[]; value: string; onPick: (code: string) => void }) {
  const [q, setQ] = useState("");
  const sorted = useMemo(() => [...banks].sort((a, b) => a.name.localeCompare(b.name, "vi")), [banks]);
  const hits = useMemo(() => sorted.map((b) => ({ b, n: rank(b, plain(q)) })).filter((r) => r.n >= 0).sort((x, y) => x.n - y.n).map((r) => r.b), [sorted, q]);
  const collection = useMemo(() => createListCollection({ items: hits, itemToValue: (b) => b.code, itemToString: (b) => b.name }), [hits]);
  return (
    <Combobox.Root className="bp" collection={collection} value={value ? [value] : []} onValueChange={(d) => onPick(d.value[0] ?? "")} openOnClick inputBehavior="autohighlight"
      onInputValueChange={(d) => setQ(d.reason === "input-change" ? d.inputValue : "")} positioning={{ sameWidth: true, gutter: 6 }} lazyMount unmountOnExit>
      <Combobox.Label>Ngân hàng</Combobox.Label>
      <Combobox.Control className="bp-in"><Combobox.Input placeholder="Tìm hoặc chọn ngân hàng" autoComplete="off" />
        <Combobox.Trigger aria-label="Mở danh sách ngân hàng"><ChevronDown size={20} /></Combobox.Trigger></Combobox.Control>
      <Portal><Combobox.Positioner className="sug-pos"><Combobox.Content className="sug bp-list">
        {hits.length ? hits.map((b) => <Combobox.Item key={b.code} item={b} className="bp-item"><Badge code={b.code} /><Combobox.ItemText>{b.name}</Combobox.ItemText>
          <Combobox.ItemIndicator><Check size={18} /></Combobox.ItemIndicator></Combobox.Item>) : <p className="hint">Không có ngân hàng này. Bạn thử tên khác nhé.</p>}
      </Combobox.Content></Combobox.Positioner></Portal>
    </Combobox.Root>
  );
}
