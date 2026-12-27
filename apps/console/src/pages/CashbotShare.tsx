import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CalendarClock, Send } from "lucide-react";
import { get, send } from "@/lib/api";
import { cn } from "@/lib/cn";
import { num, vnd, whenIso } from "@/lib/time";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { BATCH_LIVE, BatchCard, type Batch } from "@/ui/BatchCard";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Field } from "@/ui/Field";
import { Pick } from "@/ui/Pick";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tick } from "@/ui/Tick";
import { say } from "@/ui/toast";

const API = "/bots/api";
/** Trần tỉ lệ chia của bot (`cashback/pricing.py`): khách nhận tối đa 70% hoa hồng. */
const MAX_SHARE = 70;
type Rank = { code: string; label: string; rate_bps: number; applied_bps: number; members: number };
type Threshold = { key: string; label: string; unit: string; value: number; default: number; low: number; high: number };
type Policy = {
  share_bps: number; fee_bps: number; tax_reserve_bps: number; membership_enabled: boolean; ranks: Rank[];
  thresholds: Threshold[]; reserve: { account_kind: string | null; effective_at: string | null };
  account_kinds: Record<string, string>; max_reserve_bps: number;
  share_history: { id: number; share_bps: number; effective_at: string | null }[];
  reserve_history: { id: number; account_kind: string; fee_bps: number; tax_reserve_bps: number; effective_at: string | null }[];
  upcoming_shares: { id: number; share_bps: number; effective_at: string | null }[];
  upcoming_reserves: { id: number; account_kind: string; fee_bps: number; tax_reserve_bps: number; effective_at: string | null }[];
};
type Preview = {
  sample_vnd: number; recent_links: number; recent_commission: number; reserve_counts: boolean;
  rows: { code: string; label: string; before_bps: number; after_bps: number; capped: boolean; sample_before: number; sample_after: number; recent_before: number; recent_after: number }[];
};
type Change = Record<string, string | number>;
type Draft = { share: string; tiers: Record<string, string>; account: string; fee: string; tax: string; limits: Record<string, string> };

/** 6500 → «65», 98 → «0,98». */
const pct = (bps: number) => String(bps / 100).replace(".", ",");
/** «0,98» → 98. Ô trống hoặc gõ sai → null. */
const bps = (text: string) => {
  const n = Number(text.trim().replace(",", "."));
  return text.trim() === "" || !Number.isFinite(n) ? null : Math.round(n * 100);
};
const whole = (text: string) => (/^\d+$/.test(text.trim()) ? Number(text.trim()) : null);
const THRESHOLD_LABELS: Record<string, string> = {
  silver_orders: "Lên Bạc: số đơn đã hoàn", silver_vnd: "Lên Bạc: tổng tiền hoàn",
  gold_orders: "Lên Vàng: số đơn đã hoàn", gold_vnd: "Lên Vàng: tổng tiền hoàn",
};

function draftOf(p: Policy): Draft {
  return {
    share: pct(p.share_bps),
    tiers: Object.fromEntries(p.ranks.map((r) => [r.code, pct(r.rate_bps)])),
    account: p.reserve.account_kind ?? "",
    fee: pct(p.fee_bps),
    tax: pct(p.tax_reserve_bps),
    limits: Object.fromEntries(p.thresholds.map((t) => [t.key, String(t.value)])),
  };
}

function Pct({ label, value, onChange, error, disabled }: { label: string; value: string; onChange: (v: string) => void; error?: boolean; disabled?: boolean }) {
  return (
    <div className="relative self-start">
      <Field label={label} inputMode="decimal" value={value} disabled={disabled} aria-invalid={error || undefined} onChange={(e) => onChange(e.target.value)} className={cn("tnum pr-9 font-bold", error && "border-danger")} />
      <span className="pointer-events-none absolute bottom-2.5 right-3.5 font-bold text-muted" aria-hidden>%</span>
    </div>
  );
}

function Delta({ before, after }: { before: number; after: number }) {
  if (before === after) return <span className="tnum font-bold">{vnd(after)}</span>;
  return (
    <span className="tnum inline-flex flex-wrap items-center justify-end gap-x-1.5">
      <span className="text-muted line-through">{vnd(before)}</span>
      <ArrowRight size={14} className="text-muted" aria-hidden />
      <span className="font-extrabold">{vnd(after)}</span>
      <span className="text-[13px] font-bold text-water">({after > before ? "+" : "−"}{num(Math.abs(after - before))}đ)</span>
    </span>
  );
}

export function CashbotShare() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["policy", "now"], queryFn: () => get<Policy>(`${API}/policy`) });
  const batches = useQuery({ queryKey: ["policy", "batches"], queryFn: () => get<{ rows: Batch[] }>(`${API}/batches`) });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [when, setWhen] = useState("now");
  const [cancels, setCancels] = useState<Set<string>>(new Set());
  const [active, setActive] = useState<number | null>(null);
  const p = q.data;
  const refetch = q.refetch;

  useEffect(() => {
    if (p) setDraft((d) => d ?? draftOf(p));
  }, [p]);

  const watch = useQuery({
    queryKey: ["policy", "batch", active],
    queryFn: () => get<Batch>(`${API}/batches/${active}`),
    enabled: active != null,
    refetchInterval: (s) => (s.state.data && !BATCH_LIVE.includes(s.state.data.status) ? false : 3000),
  });
  const settled = watch.data && !BATCH_LIVE.includes(watch.data.status) ? watch.data.id : null;
  useEffect(() => {
    if (settled == null) return;
    // Bot vừa áp dụng (hoặc anh bấm huỷ): nạp lại mức đang dùng và đặt lại ô nhập theo đó.
    // Đặt thẳng từ dữ liệu vừa nạp: anh huỷ lô thì mức không đổi, react-query trả lại đúng object cũ nên effect [p] không chạy.
    setDraft(null);
    void refetch().then((r) => { if (r.data) setDraft(draftOf(r.data)); });
  }, [settled, refetch]);

  // Số đã gõ → điểm cơ bản, kèm lỗi dễ thấy trước khi gửi (máy chủ vẫn kiểm lại).
  const plan = useMemo(() => {
    if (!p || !draft) return null;
    const errors: string[] = [];
    const bad = new Set<string>();
    const share = bps(draft.share);
    if (share == null || share % 100 || share < 0 || share > MAX_SHARE * 100) { errors.push(`Tỉ lệ chia chung phải là số nguyên từ 0 đến ${MAX_SHARE}%.`); bad.add("share"); }
    const tiers: Record<string, number | null> = {};
    for (const r of p.ranks) {
      const v = bps(draft.tiers[r.code] ?? "");
      tiers[r.code] = v;
      if (v == null || v < 0 || v > MAX_SHARE * 100) { errors.push(`Hạng ${r.label}: từ 0 đến ${MAX_SHARE}%.`); bad.add(r.code); }
    }
    const order = p.ranks.map((r) => tiers[r.code]);
    if (order.every((v) => v != null) && order.some((v, i) => i > 0 && (v as number) < (order[i - 1] as number))) errors.push(`Hạng cao không được nhận ít hơn hạng thấp (${p.ranks.map((r) => r.label).join(" ≤ ")}).`);
    const fee = bps(draft.fee), tax = bps(draft.tax);
    if (fee == null || fee < 0 || fee > p.max_reserve_bps) { errors.push(`Phí sàn để dành: từ 0 đến ${p.max_reserve_bps / 100}%.`); bad.add("fee"); }
    if (tax == null || tax < 0 || tax > p.max_reserve_bps) { errors.push(`Thuế để dành: từ 0 đến ${p.max_reserve_bps / 100}%.`); bad.add("tax"); }
    const limits: Record<string, number | null> = {};
    for (const t of p.thresholds) {
      const v = whole(draft.limits[t.key] ?? "");
      limits[t.key] = v;
      if (v == null || v < t.low || v > t.high) { errors.push(`${THRESHOLD_LABELS[t.key] ?? t.label}: từ ${num(t.low)} đến ${num(t.high)} ${t.unit}.`); bad.add(t.key); }
    }
    if ((limits.gold_orders ?? 0) < (limits.silver_orders ?? 0) || (limits.gold_vnd ?? 0) < (limits.silver_vnd ?? 0)) errors.push("Điều kiện lên Vàng không được thấp hơn Bạc (cả số đơn và tiền).");

    const changes: Change[] = [];
    const lines: string[] = [];
    if (share != null && share !== p.share_bps) { changes.push({ type: "share", bps: share, when }); lines.push(`Tỉ lệ chia chung ${pct(p.share_bps)}% → ${pct(share)}%`); }
    for (const r of p.ranks) {
      const v = tiers[r.code];
      if (v != null && v !== r.rate_bps) { changes.push({ type: "tier", tier: r.code, bps: v }); lines.push(`Hạng ${r.label} ${pct(r.rate_bps)}% → ${pct(v)}%`); }
    }
    const reserveChanged = fee != null && tax != null && (fee !== p.fee_bps || tax !== p.tax_reserve_bps || draft.account !== (p.reserve.account_kind ?? ""));
    if (reserveChanged) {
      if (!draft.account) { errors.push("Chọn loại tài khoản nhận tiền của anh trước khi đổi mức để dành."); bad.add("account"); }
      changes.push({ type: "reserve", account_kind: draft.account, fee_bps: fee as number, tax_bps: tax as number, when });
      lines.push(`Để dành phí ${pct(p.fee_bps)}% → ${pct(fee as number)}%, thuế ${pct(p.tax_reserve_bps)}% → ${pct(tax as number)}%`);
    }
    for (const t of p.thresholds) {
      const v = limits[t.key];
      if (v != null && v !== t.value) { changes.push({ type: "threshold", key: t.key, value: v }); lines.push(`${THRESHOLD_LABELS[t.key] ?? t.label} ${num(t.value)} → ${num(v)} ${t.unit}`); }
    }
    for (const key of cancels) {
      const [kind, id] = key.split(":");
      changes.push({ type: "cancel", policy_kind: kind, policy_id: Number(id) });
      lines.push(`Huỷ lịch hẹn #${id}`);
    }
    const timed = changes.some((c) => c.type === "share" || c.type === "reserve");
    return { errors, bad, changes, lines, timed, share, tiers, fee, tax };
  }, [p, draft, when, cancels]);

  // Xem trước chỉ là phép tính đọc: gõ xong 0,5 giây thì hỏi máy chủ, số hợp lệ mới hỏi.
  const ask = useMemo(() => {
    if (!plan || plan.share == null || plan.fee == null || plan.tax == null || Object.values(plan.tiers).some((v) => v == null)) return null;
    return { share_bps: plan.share, tiers: plan.tiers as Record<string, number>, fee_bps: plan.fee, tax_bps: plan.tax };
  }, [plan]);
  const askKey = ask ? JSON.stringify(ask) : "";
  const [slowKey, setSlowKey] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setSlowKey(askKey), 500);
    return () => clearTimeout(t);
  }, [askKey]);
  const preview = useQuery({
    queryKey: ["policy", "preview", slowKey],
    queryFn: () => send<Preview>(`${API}/policy/preview`, "POST", JSON.parse(slowKey)),
    enabled: slowKey !== "",
    placeholderData: keepPreviousData,
  });

  const waiting = (watch.data ? BATCH_LIVE.includes(watch.data.status) : false) || (batches.data?.rows ?? []).some((b) => b.kind === "policy" && BATCH_LIVE.includes(b.status));
  const submit = useMutation({
    mutationFn: () => send<{ id: number }>(`${API}/policy/batch`, "POST", { changes: plan?.changes ?? [] }),
    onSuccess: (r) => {
      setActive(r.id);
      setCancels(new Set());
      // Thay đổi đã nằm trong lô: đưa ô nhập về mức đang áp dụng, thanh cuối trang tự ẩn.
      if (p) setDraft(draftOf(p));
      setWhen("now");
      say.ok(`Đã tạo lô #${r.id}. Mở Telegram bấm duyệt thì bot mới đổi mức.`);
      qc.invalidateQueries({ queryKey: ["policy", "batches"] });
    },
    onError: say.fail,
  });
  const reset = () => { if (p) setDraft(draftOf(p)); setCancels(new Set()); setWhen("now"); };
  const edit = (patch: Partial<Draft>) => setDraft((d) => (d ? { ...d, ...patch } : d));

  const pv = preview.data;
  const top = pv?.rows[pv.rows.length - 1];
  const reserveOn = pv?.reserve_counts ?? true;
  const upcoming = p ? [
    ...p.upcoming_shares.map((u) => ({ key: `share:${u.id}`, at: u.effective_at, text: `Tỉ lệ chia chung thành ${pct(u.share_bps)}%` })),
    ...p.upcoming_reserves.map((u) => ({ key: `reserve:${u.id}`, at: u.effective_at, text: `Để dành phí ${pct(u.fee_bps)}%, thuế ${pct(u.tax_reserve_bps)}% (${p.account_kinds[u.account_kind] ?? u.account_kind})` })),
  ] : [];
  const history = p ? [
    ...p.share_history.map((h) => ({ key: `s${h.id}`, at: h.effective_at, text: `Tỉ lệ chia chung ${pct(h.share_bps)}%` })),
    ...p.reserve_history.map((h) => ({ key: `r${h.id}`, at: h.effective_at, text: `Để dành phí ${pct(h.fee_bps)}%, thuế ${pct(h.tax_reserve_bps)}% (${p.account_kinds[h.account_kind] ?? h.account_kind})` })),
  ].sort((a, b) => (b.at ?? "").localeCompare(a.at ?? "")) : [];

  return (
    <Page title="Tỉ lệ chia hoa hồng" about="Sàn trả hoa hồng cho mỗi đơn. Màn này định phần nào về khách (tiền hoàn), phần nào để dành cho phí và thuế, còn lại là của anh.">
      {q.isPending || !draft ? (
        q.isError ? <Card><Failed error={q.error} retry={() => q.refetch()} /></Card> : <Card><Loading rows={6} /></Card>
      ) : q.isError || !p || !plan ? (
        <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
      ) : (
        <>
          {active != null && watch.data ? <BatchCard b={watch.data} /> : null}
          {waiting ? <p className="rounded-xl bg-warn-soft px-4 py-3 text-[14.5px] font-semibold text-warn">Đang có một lô đổi mức chờ anh bấm trên Telegram. Xử lý xong lô đó rồi mới gửi lô mới được.</p> : null}

          <Card>
            <CardHead title="Đang áp dụng: 100.000đ hoa hồng đi đâu" hint={top && pv ? `Tính như lúc bot báo giá cho khách hạng ${top.label} (hạng cao nhất).` : "Mức bot đang dùng để báo giá link mới."} />
            {top && pv ? (
              <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-2 px-5 pb-5 pt-4 text-[15px]">
                <dt className="text-muted">Sàn tính hoa hồng</dt><dd className="tnum text-right font-bold">{vnd(pv.sample_vnd)}</dd>
                {reserveOn ? (
                  <>
                    <dt className="text-muted">Để dành phí sàn ({pct(p.fee_bps)}%)</dt><dd className="tnum text-right font-bold">−{vnd(Math.round(pv.sample_vnd * p.fee_bps / 10000))}</dd>
                    <dt className="text-muted">Để dành thuế ({pct(p.tax_reserve_bps)}%)</dt><dd className="tnum text-right font-bold">−{vnd(Math.round(pv.sample_vnd * p.tax_reserve_bps / 10000))}</dd>
                  </>
                ) : null}
                <dt className="text-muted">Khách nhận ({pct(top.before_bps)}% phần còn lại)</dt><dd className="tnum text-right font-extrabold text-leaf-deep">{vnd(top.sample_before)}</dd>
                <dt className="border-t border-line pt-2 font-bold">Anh giữ</dt>
                <dd className="tnum border-t border-line pt-2 text-right font-extrabold">{vnd(pv.sample_vnd - top.sample_before - (reserveOn ? Math.round(pv.sample_vnd * p.fee_bps / 10000) + Math.round(pv.sample_vnd * p.tax_reserve_bps / 10000) : 0))}</dd>
              </dl>
            ) : preview.isError ? <Failed error={preview.error} retry={() => preview.refetch()} /> : <Loading rows={4} />}
          </Card>

          <Card>
            <CardHead title="Khách nhận bao nhiêu phần trăm" hint={p.membership_enabled ? "Mỗi hạng có mức riêng, nhưng không hạng nào vượt được tỉ lệ chia chung." : "Chế độ hạng đang tắt: mọi khách nhận theo tỉ lệ chia chung."} />
            <div className="grid gap-4 px-5 pb-5 pt-4 sm:grid-cols-2 xl:grid-cols-4">
              <Pct label={`Tỉ lệ chia chung (trần, tối đa ${MAX_SHARE}%)`} value={draft.share} disabled={waiting} error={plan.bad.has("share")} onChange={(v) => edit({ share: v })} />
              {p.ranks.map((r, i) => (
                <div key={r.code}>
                  <Pct label={`Hạng ${r.label}`} value={draft.tiers[r.code] ?? ""} disabled={waiting} error={plan.bad.has(r.code)} onChange={(v) => edit({ tiers: { ...draft.tiers, [r.code]: v } })} />
                  <p className="mt-1 text-[13px] text-muted">{i === 0 ? "Khách mới và mọi khách chưa lên hạng" : `${num(r.members)} khách`}</p>
                </div>
              ))}
            </div>
          </Card>

          <Card>
            <CardHead title="Để dành cho phí sàn và thuế" hint={reserveOn ? "Trừ khỏi hoa hồng trước khi chia cho khách." : "Công thức báo giá đang dùng chưa trừ khoản này: đổi ở đây không đổi số khách nhận."} />
            <div className="grid gap-4 px-5 pb-5 pt-4 sm:grid-cols-3">
              <Pct label="Phí sàn" value={draft.fee} disabled={waiting} error={plan.bad.has("fee")} onChange={(v) => edit({ fee: v })} />
              <Pct label="Thuế" value={draft.tax} disabled={waiting} error={plan.bad.has("tax")} onChange={(v) => edit({ tax: v })} />
              <Pick label="Tài khoản nhận tiền của anh" disabled={waiting} value={draft.account} onChange={(v) => edit({ account: v })} options={Object.entries(p.account_kinds).map(([value, label]) => ({ value, label }))} className={cn(plan.bad.has("account") && "[&_button]:border-danger")} />
            </div>
          </Card>

          <Card>
            <CardHead title="Khách nhận bao nhiêu tiền, trước và sau khi đổi" hint={pv ? `Đơn mẫu là ${vnd(pv.sample_vnd)} hoa hồng. Cột cuối cộng ${num(pv.recent_links)} link khách tạo gần nhất (tổng hoa hồng ước tính ${vnd(pv.recent_commission)}).` : undefined} />
            {!ask ? (
              <p className="px-5 pb-5 text-[14.5px] text-muted">Điền đủ các ô phần trăm bằng số hợp lệ thì bảng này tính lại.</p>
            ) : preview.isError ? <Failed error={preview.error} retry={() => preview.refetch()} /> : !pv ? <Loading rows={3} /> : (
              <div className={cn("overflow-x-auto", preview.isFetching && "opacity-60")}>
                <table className="w-full min-w-[560px] text-[14.5px]">
                  <thead>
                    <tr className="border-y border-line bg-paper text-left text-[13px] text-muted">
                      <th className="px-5 py-2.5 font-bold">Hạng</th>
                      <th className="px-3 py-2.5 text-right font-bold">Mức áp dụng</th>
                      <th className="px-3 py-2.5 text-right font-bold">Trên đơn mẫu</th>
                      <th className="px-5 py-2.5 text-right font-bold">Trên {num(pv.recent_links)} link gần nhất</th>
                    </tr>
                  </thead>
                  <tbody>
                    {pv.rows.map((r) => (
                      <tr key={r.code} className="border-b border-line last:border-b-0">
                        <th scope="row" className="px-5 py-3 text-left font-extrabold">
                          {r.label}
                          {r.capped ? <Badge tone="warn" className="ml-2">bị trần chung giữ lại</Badge> : null}
                        </th>
                        <td className="tnum px-3 py-3 text-right">{r.before_bps === r.after_bps ? <b>{pct(r.after_bps)}%</b> : <><span className="text-muted line-through">{pct(r.before_bps)}%</span> <b>{pct(r.after_bps)}%</b></>}</td>
                        <td className="px-3 py-3 text-right"><Delta before={r.sample_before} after={r.sample_after} /></td>
                        <td className="px-5 py-3 text-right"><Delta before={r.recent_before} after={r.recent_after} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card>
            <CardHead title="Điều kiện lên hạng" hint="Khách phải đạt cả số đơn và tổng tiền hoàn của hạng đó." />
            <div className="grid gap-4 px-5 pb-5 pt-4 sm:grid-cols-2 xl:grid-cols-4">
              {p.thresholds.map((t) => (
                <div key={t.key}>
                  <Field label={THRESHOLD_LABELS[t.key] ?? t.label} inputMode="numeric" value={draft.limits[t.key] ?? ""} disabled={waiting} aria-invalid={plan.bad.has(t.key) || undefined} onChange={(e) => edit({ limits: { ...draft.limits, [t.key]: e.target.value } })} className={cn("tnum font-bold", plan.bad.has(t.key) && "border-danger")} />
                  <p className="mt-1 text-[13px] text-muted">Tính bằng {t.unit === "đ" ? "đồng" : t.unit} · mặc định {num(t.default)}</p>
                </div>
              ))}
            </div>
          </Card>

          <Card>
            <CardHead title="Lịch đổi mức đã hẹn" hint="Mức đã duyệt nhưng chưa tới giờ hiệu lực. Tick để huỷ, gửi cùng lô." />
            {upcoming.length === 0 ? <Empty title="Không có lịch hẹn nào" /> : (
              <ul>
                {upcoming.map((u) => (
                  <li key={u.key} className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line px-5 py-3">
                    <CalendarClock size={18} className="shrink-0 text-water" aria-hidden />
                    <div className="min-w-0 flex-1 basis-56">
                      <p className="font-bold">{u.text}</p>
                      <p className="text-[13.5px] text-muted">Hiệu lực {u.at ? whenIso(u.at) : "chưa rõ giờ"}</p>
                    </div>
                    <Tick checked={cancels.has(u.key)} disabled={waiting} onChange={(on) => setCancels((s) => { const n = new Set(s); if (on) n.add(u.key); else n.delete(u.key); return n; })}>Huỷ lịch này</Tick>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card>
            <CardHead title="Các lần đã đổi" hint="Mới nhất ở trên. Chưa đổi tỉ lệ chia chung lần nào thì bot dùng mức trong cấu hình." />
            {history.length === 0 ? <Empty title="Chưa đổi lần nào" /> : (
              <ul>
                {history.map((h) => (
                  <li key={h.key} className="flex flex-wrap justify-between gap-x-5 gap-y-1 border-t border-line px-5 py-3 text-[14.5px]">
                    <span className="font-bold">{h.text}</span>
                    <span className="text-muted">từ {h.at ? whenIso(h.at) : "chưa rõ giờ"}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}

      {plan && (plan.changes.length || plan.errors.length) ? (
        <>
          <div className="h-44" aria-hidden />
          <div className="fixed inset-x-0 bottom-[var(--tab)] z-30 border-t border-navy-2 bg-navy px-4 py-3 text-white lg:left-[272px]" role="region" aria-label="Thay đổi chưa gửi">
            <div className="mx-auto flex max-w-[1180px] flex-wrap items-end justify-between gap-x-6 gap-y-3">
              <div className="min-w-0 flex-1 basis-72">
                {plan.errors.length ? (
                  <ul className="text-[14.5px] font-semibold text-[#ffd9a8]" role="alert">
                    {plan.errors.map((e) => <li key={e}>{e}</li>)}
                  </ul>
                ) : (
                  <>
                    <p className="font-bold">{plan.changes.length} thay đổi chưa gửi</p>
                    <ul className="mt-0.5 max-h-24 overflow-y-auto text-[14px] text-[#d6ebe2]">
                      {plan.lines.map((l) => <li key={l}>{l}</li>)}
                    </ul>
                  </>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {plan.timed && !plan.errors.length ? (
                  <Segments label="Tỉ lệ chung và mức để dành áp dụng khi nào" value={when} onChange={(v) => setWhen(v || "now")} items={[{ value: "now", label: "Ngay khi anh duyệt" }, { value: "tomorrow", label: "Từ 0 giờ ngày mai" }]} />
                ) : null}
                <Button tone="ghost" className="!text-[#d6ebe2] hover:!bg-navy-2" onClick={reset}>Bỏ thay đổi</Button>
                <Button busy={submit.isPending} disabled={waiting || plan.errors.length > 0 || plan.changes.length === 0} onClick={() => submit.mutate()}>
                  <Send size={17} aria-hidden /> Gửi duyệt qua Telegram
                </Button>
              </div>
            </div>
          </div>
        </>
      ) : null}
    </Page>
  );
}
