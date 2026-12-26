import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Tag } from "lucide-react";
import { get, send } from "@/lib/api";
import { cn } from "@/lib/cn";
import { num, vnd } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Drawer } from "@/ui/Drawer";
import { Field } from "@/ui/Field";
import { Pager } from "@/ui/Pager";
import { Pick } from "@/ui/Pick";
import { SearchBox } from "@/ui/SearchBox";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tile } from "@/ui/Tile";
import { Toggle } from "@/ui/Toggle";
import { say } from "@/ui/toast";

const API = "/bots/api/store";
const PAGE = 20;
type Markup = { code: string; kind: "pct" | "vnd"; value: number; label: string };
type Product = { id: number; name: string; price: number; cost: number | null; active: boolean; why?: string | null; available: boolean; fatcat: boolean; margin: number | null; base: number | null; own: Markup | null; sold: number; revenue: number; reserve: number };
type Products = { global: Markup | null; presets: Markup[]; products: Product[] };
type Preview = {
  rows: { id: number; name: string; cost: number; base: number; price: number; new_price: number; own: Markup | null; sold: number }[];
  changed: number; projection: { sold: number; revenue: number; profit: number; new_revenue: number; new_profit: number };
};

const pct = (part: number, whole: number) => (whole > 0 ? `${String(Math.round((part * 1000) / whole) / 10).replace(".", ",")}%` : "—");
/** Ô tự nhập → mã mức tăng của bot: «7,5» phần trăm → p750, «5000» đồng → v5000. Sai hoặc quá trần → null. */
function customCode(kind: string, text: string): string | null {
  const n = Number(text.trim().replace(/\./g, kind === "vnd" ? "" : ".").replace(",", "."));
  if (text.trim() === "" || !Number.isFinite(n) || n < 0) return null;
  if (kind === "pct") return n <= 200 ? `p${Math.round(n * 100)}` : null;
  return Number.isInteger(n) && n <= 5_000_000 ? `v${n}` : null;
}

/** Chọn một mức tăng: mức có sẵn của bot hoặc tự nhập. `allowCommon`: thêm lựa chọn «theo mức chung» (bỏ mức riêng). */
function MarkupChoice({ presets, value, onChange, allowCommon }: { presets: Markup[]; value: string; onChange: (code: string) => void; allowCommon?: boolean }) {
  const [mode, setMode] = useState(value && !presets.some((p) => p.code === value) && value !== "x" ? "custom" : value);
  const [kind, setKind] = useState("pct");
  const [text, setText] = useState("");
  const pick = (m: string, k = kind, t = text) => { setMode(m); onChange(m === "custom" ? customCode(k, t) ?? "" : m); };
  return (
    <div className="grid gap-3">
      <Pick
        label="Mức tăng so với giá gốc"
        value={mode}
        onChange={(m) => pick(m)}
        options={[
          ...(allowCommon ? [{ value: "x", label: "Theo mức chung", hint: "Bỏ mức riêng của món này" }] : []),
          ...presets.map((p) => ({ value: p.code, label: p.label === "không tăng" ? "Không tăng" : p.label })),
          { value: "custom", label: "Tự nhập mức khác" },
        ]}
      />
      {mode === "custom" ? (
        <div className="grid grid-cols-[auto_minmax(0,1fr)] items-end gap-3">
          <Segments label="Tăng theo" value={kind} onChange={(k) => { const next = k || "pct"; setKind(next); pick("custom", next, text); }} items={[{ value: "pct", label: "Phần trăm" }, { value: "vnd", label: "Số tiền" }]} />
          <Field label={kind === "pct" ? "Tăng bao nhiêu % (tối đa 200)" : "Tăng bao nhiêu đồng (tối đa 5.000.000)"} inputMode="decimal" value={text} onChange={(e) => { setText(e.target.value); pick("custom", kind, e.target.value); }} className="tnum font-bold" />
        </div>
      ) : null}
    </div>
  );
}

function PreviewTable({ code, productId, current }: { code: string; productId: number | null; current: string }) {
  const q = useQuery({
    queryKey: ["store", "markup-preview", productId, code],
    // Xem trước là phép tính đọc: máy chủ không ghi gì.
    queryFn: () => send<Preview>(`${API}/markup/preview`, "POST", { product_id: productId, code }),
    enabled: code !== "" && code !== current,
    placeholderData: keepPreviousData,
  });
  if (code === "" || code === current) return null;
  if (q.isPending) return <Loading rows={3} />;
  if (q.isError) return <Failed error={q.error} retry={() => q.refetch()} />;
  const d = q.data;
  const moved = d.rows.filter((r) => r.new_price !== r.price);
  const p = d.projection;
  return (
    <div className={cn(q.isFetching && "opacity-60")}>
      <p className="px-5 py-3 text-[14.5px]">
        {moved.length ? <><b>{num(moved.length)}</b> món đổi giá.</> : "Không món nào đổi giá với mức này."}{" "}
        {p.sold ? <>30 ngày qua bán {num(p.sold)} món, lãi {vnd(p.profit)}. Nếu bán chừng đó món với giá mới, lãi sẽ là <b className="tnum">{vnd(p.new_profit)}</b>.</> : null}
      </p>
      {moved.length ? (
        <ul className="max-h-80 overflow-y-auto border-t border-line" tabIndex={0}>
          {moved.map((r) => (
            <li key={r.id} className="flex flex-wrap items-baseline justify-between gap-x-5 gap-y-1 border-b border-line px-5 py-2.5 text-[14.5px] last:border-b-0">
              <span className="min-w-0 flex-1 basis-56 font-bold wrap-anywhere">{r.name}{r.own ? <Badge tone="water" className="ml-2">mức riêng {r.own.label}</Badge> : null}</span>
              <span className="tnum inline-flex items-center gap-1.5">
                <span className="text-muted line-through">{vnd(r.price)}</span>
                <ArrowRight size={14} className="text-muted" aria-hidden />
                <b>{vnd(r.new_price)}</b>
                <span className="text-[13px] text-muted">(vốn {vnd(r.cost)})</span>
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function OwnDrawer({ product, presets, common, onClose }: { product: Product | null; presets: Markup[]; common: Markup | null; onClose: () => void }) {
  const qc = useQueryClient();
  const current = product?.own?.code ?? "x";
  const [code, setCode] = useState(current);
  const apply = useMutation({
    mutationFn: () => send<{ changed: number }>(`${API}/markup`, "POST", { product_id: product?.id, code }),
    onSuccess: (r) => { say.ok(r.changed ? "Đã đổi giá món này trên bot." : "Đã lưu mức, giá món này không đổi."); qc.invalidateQueries({ queryKey: ["store"] }); onClose(); },
    onError: say.fail,
  });
  return (
    <Drawer open={product != null} onClose={onClose} title="Mức tăng riêng cho một món">
      {product ? (
        <div className="grid gap-4">
          <div>
            <p className="text-[16px] font-extrabold wrap-anywhere">{product.name}</p>
            <p className="tnum mt-1 text-[14px] text-muted">Giá gốc {vnd(product.base)} · giá vốn {vnd(product.cost)} · đang bán {vnd(product.price)}</p>
            <p className="mt-1 text-[14px] text-muted">Đang {product.own ? `dùng mức riêng ${product.own.label}` : `theo mức chung ${common?.label ?? "không tăng"}`}.</p>
          </div>
          <MarkupChoice key={product.id} presets={presets} value={current} onChange={setCode} allowCommon />
          <div className="overflow-hidden rounded-xl border border-line"><PreviewTable code={code} productId={product.id} current={current} /></div>
          <Button busy={apply.isPending} disabled={code === "" || code === current} onClick={() => apply.mutate()}>Lưu và đổi giá ngay</Button>
          <p className="text-[13.5px] text-muted">Giá bán không bao giờ thấp hơn giá vốn.</p>
        </div>
      ) : null}
    </Drawer>
  );
}

export function StorePrices() {
  const qc = useQueryClient();
  const f = useFilters();
  const q = useQuery({ queryKey: ["store", "products"], queryFn: () => get<Products>(`${API}/products`) });
  const [code, setCode] = useState("");
  const [asking, setAsking] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);
  const d = q.data;
  const all = d?.products ?? [];
  const common = d?.global?.code ?? "v0";

  const applyCommon = useMutation({
    mutationFn: () => send<{ changed: number }>(`${API}/markup`, "POST", { product_id: null, code }),
    onSuccess: (r) => { say.ok(`Đã đổi mức chung, ${num(r.changed)} món đổi giá trên bot.`); setAsking(false); setCode(""); qc.invalidateQueries({ queryKey: ["store"] }); },
    onError: say.fail,
  });
  const flip = useMutation({
    mutationFn: (v: { id: number; active: boolean }) => send(`${API}/products/${v.id}/active`, "POST", { active: v.active }),
    onSuccess: (_r, v) => { say.ok(v.active ? "Đã mở bán." : "Đã tạm ngưng bán."); qc.invalidateQueries({ queryKey: ["store"] }); },
    onError: say.fail,
  });

  const GROUPS = [
    { value: "", label: "Đang bán", test: (p: Product) => p.active && p.available },
    { value: "het", label: "Đang bán, nguồn hết hàng", test: (p: Product) => p.active && !p.available },
    { value: "tat", label: "Tạm ngưng", test: (p: Product) => !p.active },
    { value: "tatca", label: "Tất cả", test: () => true },
  ];
  const group = GROUPS.find((g) => g.value === f.get("loc")) ?? GROUPS[0];
  const text = f.get("tim").trim().toLowerCase();
  const rows = all.filter((p) => group.test(p) && (!text || p.name.toLowerCase().includes(text)));
  const page = rows.slice((f.page - 1) * PAGE, f.page * PAGE);
  const chosen = d?.presets.find((p) => p.code === code)?.label ?? (code.startsWith("p") ? `+${String(Number(code.slice(1)) / 100).replace(".", ",")}%` : code ? `+${vnd(Number(code.slice(1)))}` : "");
  const fatcat = all.filter((p) => p.fatcat);

  return (
    <Page title="Giá bán & hàng" about="Các món AI Store đang bán: giá vốn, giá bán, lãi mỗi món. Đổi mức tăng giá và mở / ngưng bán từng món; không đụng ví khách nên làm thẳng ở đây.">
      {q.isPending ? (
        <Card><Loading rows={8} /></Card>
      ) : q.isError || !d ? (
        <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-5">
            <Tile label="Đang bán, nguồn còn hàng" value={num(all.filter(GROUPS[0].test).length)} note={`trên ${num(all.length)} món trong kho`} tone="good" />
            <Tile label="Đang bán nhưng nguồn hết hàng" value={num(all.filter(GROUPS[1].test).length)} note="Khách thấy món nhưng chưa mua được" />
            <Tile label="Tạm ngưng bán" value={num(all.filter(GROUPS[2].test).length)} />
            <Tile label="Hàng dự trữ còn" value={num(all.reduce((n, p) => n + p.reserve, 0))} note={`${num(all.filter((p) => p.reserve > 0).length)} món có sẵn tài khoản để giao ngay`} tone={all.some((p) => p.reserve > 0) ? "good" : undefined} />
            <Tile label="Mức tăng chung hàng FatCat" value={d.global?.label === "không tăng" || !d.global ? "Không tăng" : d.global.label} note={`${num(fatcat.length)} món FatCat, ${num(fatcat.filter((p) => p.own).length)} món có mức riêng`} />
          </div>

          <Card>
            <CardHead title="Mức tăng giá chung cho hàng FatCat" hint="Giá bán = giá gốc FatCat + mức tăng. Món đã có mức riêng thì giữ mức riêng." />
            <div className="grid gap-4 px-5 pb-5 pt-4 lg:grid-cols-[minmax(0,26rem)_auto] lg:items-end">
              <MarkupChoice presets={d.presets} value={common} onChange={setCode} />
              <Button disabled={code === "" || code === common} onClick={() => setAsking(true)}><Tag size={17} aria-hidden /> Áp dụng mức chung mới</Button>
            </div>
            <div className="border-t border-line empty:hidden"><PreviewTable code={code} productId={null} current={common} /></div>
          </Card>

          <Card>
            <CardHead title="Các món trong kho" hint="Lãi mỗi món = giá bán − giá vốn." />
            <div className="flex flex-wrap items-center gap-3 px-5 py-3">
              <Segments label="Lọc món" value={group.value} onChange={(v) => f.set({ loc: v || null })} items={GROUPS.map((g) => ({ value: g.value, label: g.label, count: all.filter(g.test).length }))} />
              <SearchBox label="Tìm món" placeholder="Tìm theo tên món" value={f.get("tim")} onSearch={(v) => f.set({ tim: v || null })} />
            </div>
            {rows.length === 0 ? <Empty title="Không có món nào khớp" /> : (
              <ul>
                {page.map((p) => (
                  <li key={p.id} className="grid gap-x-6 gap-y-2 border-t border-line px-5 py-3.5 lg:grid-cols-[minmax(0,1fr)_auto_15rem] lg:items-center">
                    <div className="min-w-0">
                      <p className={cn("font-bold wrap-anywhere", !p.active && "text-muted")}>{p.name}</p>
                      {!p.active && p.why ? <p className="mt-0.5 text-[13.5px] text-muted">Đang ẩn: {p.why}</p> : null}
                      <p className="mt-1 flex flex-wrap items-center gap-1.5 text-[13.5px] text-muted">
                        <Badge tone={p.fatcat ? "water" : "quiet"}>{p.fatcat ? "FatCat" : "nguồn khác"}</Badge>
                        {!p.available ? <Badge tone="warn">nguồn hết hàng</Badge> : null}
                        {p.own ? <Badge tone="navy">mức riêng {p.own.label}</Badge> : null}
                        {p.reserve > 0 ? <Badge tone="leaf">dự trữ {num(p.reserve)}</Badge> : null}
                        {p.fatcat && p.sold ? <span className="tnum">30 ngày bán {num(p.sold)} món</span> : null}
                      </p>
                    </div>
                    <dl className="tnum grid grid-cols-3 gap-x-3 lg:gap-x-6 lg:text-right text-[14px]">
                      <div><dt className="text-[12.5px] text-muted">Giá vốn</dt><dd className="font-bold">{p.cost == null ? "chưa có" : vnd(p.cost)}</dd></div>
                      <div><dt className="text-[12.5px] text-muted">Giá bán</dt><dd className="font-extrabold">{vnd(p.price)}</dd></div>
                      <div><dt className="text-[12.5px] text-muted">Lãi mỗi món</dt><dd className={cn("font-bold", p.margin != null && p.margin <= 0 && "text-danger")}>{p.margin == null ? "—" : <>{vnd(p.margin)} <span className="text-[12.5px] font-normal text-muted">({pct(p.margin, p.price)})</span></>}</dd></div>
                    </dl>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <Toggle title="Bán món này" checked={p.active} disabled={flip.isPending && flip.variables?.id === p.id} onChange={(on) => flip.mutate({ id: p.id, active: on })} />
                      {p.base != null ? <Button size="sm" tone="soft" onClick={() => setOpenId(p.id)}>Mức riêng</Button> : null}
                    </div>
                  </li>
                ))}
              </ul>
            )}
            <Pager total={rows.length} pageSize={PAGE} page={f.page} onPage={(n) => f.set({ trang: n })} unit="món" />
            <p className="border-t border-line bg-paper px-5 py-3 text-[14px] text-muted">Mức tăng của món «nguồn khác» và của món nguồn đang hết hàng chưa chỉnh được ở đây, vẫn chỉnh trong bot AI Store.</p>
          </Card>
        </>
      )}

      <Confirm open={asking} onClose={() => setAsking(false)} title={`Đổi mức tăng chung thành ${chosen === "không tăng" ? "không tăng" : chosen}?`} action="Đổi giá ngay" cancel="Chưa đổi" tone="leaf" busy={applyCommon.isPending} onConfirm={() => applyCommon.mutate()}>
        Giá các món FatCat không có mức riêng sẽ đổi ngay trên bot, khách thấy giá mới từ lượt mua kế tiếp. Muốn quay lại thì chọn lại mức cũ ({d?.global?.label ?? "không tăng"}).
      </Confirm>
      <OwnDrawer key={openId ?? "none"} product={all.find((p) => p.id === openId) ?? null} presets={d?.presets ?? []} common={d?.global ?? null} onClose={() => setOpenId(null)} />
    </Page>
  );
}
