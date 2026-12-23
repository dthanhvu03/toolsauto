"use client";
// Ô nhập có gợi ý (Ark UI Combobox + TanStack Query): gõ là hiện món kèm ảnh, giá từ kho web. Tải sau khi trang đã hiện (SearchBar).
import { Combobox, createListCollection } from "@ark-ui/react/combobox";
import { Portal } from "@ark-ui/react/portal";
import { QueryClient, QueryClientProvider, keepPreviousData, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { short, vnd } from "@/lib/format";
import { isLink } from "@/lib/link";
import type { Hit, Suggest } from "@/lib/search";
import { searchTerm, track } from "@/lib/track";
import { Icon } from "./Icon";
import type { FieldProps } from "./SearchBar";

type Row = { value: string; label: string; hit?: Hit };
const sleep = (ms: number, signal: AbortSignal) => new Promise<void>((ok, no) => {
  const t = setTimeout(ok, ms);
  signal.addEventListener("abort", () => { clearTimeout(t); no(signal.reason); });
});

function Field({ text, onText, input }: FieldProps) {
  const router = useRouter();
  const q = text.trim(), ask = q.length >= 2 && q.length <= 80 && !isLink(q);
  const { data } = useQuery({
    queryKey: ["goi-y", q.toLowerCase()], enabled: ask, staleTime: 60_000, placeholderData: keepPreviousData,
    queryFn: async ({ signal }): Promise<Suggest> => {
      await sleep(180, signal); // khách còn gõ thì lượt này bị huỷ, không gọi máy chủ
      const res = await fetch(`/danh-muc/goi-y?q=${encodeURIComponent(q)}`, { signal });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    },
  });
  const rows = useMemo<Row[]>(() => !ask || !data ? [] : [
    ...data.words.map((w) => ({ value: `w:${w}`, label: w })),
    ...data.items.map((hit) => ({ value: `i:${hit.id}`, label: hit.name, hit })),
  ], [ask, data]);
  const collection = useMemo(() => createListCollection({ items: rows, itemToValue: (r) => r.value, itemToString: (r) => r.label }), [rows]);

  function go(row?: Row) {
    if (!row) return;
    if (row.hit) { track("search_suggest_pick", { search_term: searchTerm(q) }); router.push(row.hit.href); return; }
    onText(row.label);
    track("search_submit", { search_term: searchTerm(row.label), method: "suggestion" });
    router.push(`/tim-kiem?q=${encodeURIComponent(row.label)}`);
  }

  return (
    <Combobox.Root className="sug-root" collection={collection} value={[]} inputValue={text} allowCustomValue selectionBehavior="preserve" inputBehavior="none"
      onInputValueChange={(d) => { if (d.reason === "input-change") onText(d.inputValue); }}
      onValueChange={(d) => go(d.items[0])} positioning={{ sameWidth: true, placement: "bottom", flip: false, gutter: 8, getAnchorElement: () => document.getElementById("tim-mon") }} openOnClick lazyMount unmountOnExit>
      <Combobox.Control className="sug-control"><Combobox.Input {...input} /></Combobox.Control>
      <Portal><Combobox.Positioner className="sug-pos">{rows.length ? (
        <Combobox.Content className="sug">
          {rows.map((r) => (
            <Combobox.Item key={r.value} item={r} className={r.hit ? "sug-item" : "sug-word"}>
              {r.hit ? <>
                {r.hit.thumb ? <img src={r.hit.thumb} alt="" width={52} height={52} referrerPolicy="no-referrer" /> : <span className="ph" />}
                <span><b>{r.hit.name}</b><small><strong>{vnd(r.hit.price)}</strong>{r.hit.cashback > 0 ? <em>Hoàn ≈{short(r.hit.cashback)}</em> : null}</small></span>
              </> : <><Icon name="search" size={16} />{r.label}</>}
            </Combobox.Item>
          ))}
        </Combobox.Content>) : null}</Combobox.Positioner></Portal>
    </Combobox.Root>
  );
}

export default function SearchSuggest(props: FieldProps) {
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } } }));
  return <QueryClientProvider client={client}><Field {...props} /></QueryClientProvider>;
}
