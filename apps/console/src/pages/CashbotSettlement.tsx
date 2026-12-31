import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, CircleAlert, CircleCheck, RefreshCw, Send } from "lucide-react";
import { get, send } from "@/lib/api";
import { cn } from "@/lib/cn";
import { num, vnd, whenIso } from "@/lib/time";
import { PLATFORMS, asPlatform, siteName } from "@/lib/platform";
import { useFilters } from "@/lib/useFilters";
import { Segments } from "@/ui/Segments";
import { Page } from "@/shell/Page";
import { Badge, type Tone } from "@/ui/Badge";
import { BATCH_LIVE, BatchCard, type Batch } from "@/ui/BatchCard";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Drawer } from "@/ui/Drawer";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tick } from "@/ui/Tick";
import { Tile } from "@/ui/Tile";
import { say } from "@/ui/toast";

const API = "/bots/api";
type Period = {
  batch_id: number; period: string; status: string; status_label: string; matched: boolean; payment_ref: string | null;
  commission: number | null; fee: number | null; tax: number | null; payout: number | null; received: number | null;
  own_commission: number; customer: number; owner: number | null; confirm_amount: number | null;
};
type Adjustment = { id: number; order: string; old: number; new: number; delta: number; detected_at: string };
type Overview = { periods: Period[]; adjustments: Adjustment[]; history: { at: string; action: string; batch_id: number | null; actor: string }[] };
type Detail = {
  batch_id: number; period: string; status: string; status_label: string; payment_ref: string | null; reversed: boolean;
  rows: [string, number | null][]; split: [string, number | null][]; customer: number | null; owner: number | null;
  discrepancies: { label: string; amount: number | null; detail: string }[];
  items: { order: string; is_bot: boolean; approved: number | null; settled: number | null; match_label: string }[];
  evidence: { id: number; kind: string; ref: string; verification: string; recorded_at: string; viewed: boolean; viewed_at: string | null }[];
};
type Change = { type: "bank"; batch_id: number; amount: number } | { type: "adjust"; adjustment_id: number };

const siteCode = (p: { payment_ref: string | null }) => ((p.payment_ref ?? "").startsWith("tiktok-") ? "tiktok" : "shopee");
const site = (p: { payment_ref: string | null }) => siteName(siteCode(p));
/** «2026-12» → «tháng 12/2026». */
const month = (period: string) => (/^\d{4}-\d{2}$/.test(period) ? `tháng ${period.slice(5)}/${period.slice(0, 4)}` : period);
const tone = (status: string): Tone => (status === "MATCHED" ? "leaf" : status === "DISPUTED" ? "danger" : status === "REVERSED" ? "quiet" : "water");
const sum = (rows: Period[], pick: (p: Period) => number | null) => rows.reduce((n, p) => n + (pick(p) ?? 0), 0);

function Amounts({ rows }: { rows: [string, number | null][] }) {
  return (
    <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-1.5 rounded-xl border border-line bg-card p-4 text-[14.5px]">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-muted">{k}</dt>
          <dd className="tnum text-right font-bold">{vnd(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

function PeriodDrawer({ id, onClose }: { id: number | null; onClose: () => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settlement", "one", id], queryFn: () => get<Detail>(`${API}/settlement/${id}`), enabled: id != null });
  const refresh = () => qc.invalidateQueries({ queryKey: ["settlement"] });
  const again = useMutation({
    mutationFn: () => send<{ status_label: string }>(`${API}/settlement/${id}/reconcile`, "POST", {}),
    onSuccess: (r) => { say.ok(`Đã so lại sổ với chứng từ: ${r.status_label}.`); refresh(); },
    onError: say.fail,
  });
  const seen = useMutation({
    mutationFn: (evidence: number) => send(`${API}/settlement/evidence/${evidence}/seen`, "POST", {}),
    onSuccess: () => { say.ok("Đã ghi là anh đã xem chứng từ."); refresh(); },
    onError: say.fail,
  });
  const d = q.data;
  return (
    <Drawer open={id != null} onClose={onClose} title={d ? `Đợt #${d.batch_id} · ${month(d.period)}` : "Chi tiết đợt"}>
      {q.isPending ? (
        <Loading rows={6} />
      ) : q.isError ? (
        <Failed error={q.error} retry={() => q.refetch()} />
      ) : d ? (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={tone(d.status)}>{d.status_label}</Badge>
            {d.payment_ref ? <span className="font-mono text-[13.5px] text-muted wrap-anywhere">mã {d.payment_ref}</span> : null}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Tile label="Của khách (tiền hoàn)" value={vnd(d.customer)} />
            <Tile label="Phần anh" value={vnd(d.owner)} note={d.owner == null ? "tính được khi tiền về" : undefined} />
          </div>
          <section>
            <h3 className="mb-2 text-[15.5px]">Số sàn báo cho đợt này</h3>
            <Amounts rows={d.rows} />
          </section>
          <section>
            <h3 className="mb-2 text-[15.5px]">Chia theo loại đơn</h3>
            <Amounts rows={d.split} />
          </section>
          {d.discrepancies.length ? (
            <section className="rounded-xl bg-warn-soft p-4 text-warn">
              <h3 className="flex items-center gap-2 text-[15.5px] !text-warn"><CircleAlert size={18} aria-hidden /> Chỗ chưa khớp</h3>
              <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-[14.5px]">
                {d.discrepancies.map((x, i) => <li key={i} className="wrap-anywhere">{x.label}{x.amount != null ? `: ${vnd(x.amount)}` : ""}{x.detail ? ` (${x.detail})` : ""}</li>)}
              </ul>
            </section>
          ) : (
            <p className="flex items-center gap-2 text-[14.5px] font-semibold text-leaf-deep"><CircleCheck size={17} aria-hidden /> Sổ của bot và chứng từ không lệch nhau.</p>
          )}
          {!d.reversed ? (
            <div>
              <Button tone="soft" busy={again.isPending} onClick={() => again.mutate()}>
                <RefreshCw size={16} aria-hidden /> So lại sổ với chứng từ
              </Button>
              <p className="mt-1.5 text-[13.5px] text-muted">Chỉ tính lại tình trạng khớp hay lệch, không đổi tiền của ai.</p>
            </div>
          ) : null}
          <section>
            <h3 className="mb-2 text-[15.5px]">Chứng từ</h3>
            {d.evidence.length === 0 ? <p className="text-[14.5px] text-muted">Chưa có chứng từ nào.</p> : (
              <ul className="overflow-hidden rounded-xl border border-line bg-card">
                {d.evidence.map((e) => (
                  <li key={e.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-line px-3.5 py-2.5 first:border-t-0">
                    <div className="min-w-0">
                      <p className="text-[14.5px] font-bold">{e.kind}</p>
                      <p className="text-[13px] text-muted wrap-anywhere">{e.ref} · {e.verification} · nhập {whenIso(e.recorded_at)}</p>
                    </div>
                    {e.viewed ? <span className="text-[13.5px] font-semibold text-leaf-deep">Anh đã xem {whenIso(e.viewed_at)}</span> : (
                      <Button tone="soft" size="sm" busy={seen.isPending} onClick={() => seen.mutate(e.id)}>Đã xem</Button>
                    )}
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-1.5 text-[13.5px] text-muted">«Đã xem» chỉ ghi là anh đã đọc chứng từ, không phải xác minh và không đổi tiền.</p>
          </section>
          <section>
            <h3 className="mb-2 text-[15.5px]">Đơn trong đợt ({num(d.items.length)})</h3>
            {d.items.length === 0 ? <p className="text-[14.5px] text-muted">Báo cáo của sàn chưa có danh sách đơn.</p> : (
              <div className="overflow-x-auto rounded-xl border border-line bg-card">
                <table className="w-full min-w-[430px] text-left text-[14px]">
                  <thead className="bg-soft text-[12.5px] font-extrabold uppercase tracking-[0.05em] text-muted">
                    <tr><th className="px-3 py-2">Mã đơn</th><th className="px-3 py-2 text-right">Bot ghi</th><th className="px-3 py-2 text-right">Sàn trả</th><th className="px-3 py-2">Kết quả</th></tr>
                  </thead>
                  <tbody>
                    {d.items.map((r, i) => (
                      <tr key={i} className="border-t border-line">
                        <td className="px-3 py-1.5"><span className="font-mono text-[13px]">{r.order}</span>{r.is_bot ? null : <span className="ml-1.5 text-[12.5px] text-muted">ngoài bot</span>}</td>
                        <td className="tnum px-3 py-1.5 text-right">{vnd(r.approved)}</td>
                        <td className="tnum px-3 py-1.5 text-right font-bold">{vnd(r.settled)}</td>
                        <td className="px-3 py-1.5">{r.match_label}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      ) : null}
    </Drawer>
  );
}

export function CashbotSettlement() {
  const f = useFilters();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settlement", "all"], queryFn: () => get<Overview>(`${API}/settlement`) });
  const batches = useQuery({ queryKey: ["settlement", "batches"], queryFn: () => get<{ rows: Batch[] }>(`${API}/batches`) });
  const [banks, setBanks] = useState<Set<number>>(new Set());
  const [adjusts, setAdjusts] = useState<Set<number>>(new Set());
  const [openId, setOpenId] = useState<number | null>(null);
  const [active, setActive] = useState<number | null>(null);

  const watch = useQuery({
    queryKey: ["settlement", "batch", active],
    queryFn: () => get<Batch>(`${API}/batches/${active}`),
    enabled: active != null,
    refetchInterval: (s) => (s.state.data && !BATCH_LIVE.includes(s.state.data.status) ? false : 3000),
  });
  const settled = watch.data && !BATCH_LIVE.includes(watch.data.status) ? watch.data.id : null;
  useEffect(() => {
    if (settled != null) qc.invalidateQueries({ queryKey: ["settlement"] });
  }, [settled, qc]);

  const d = q.data;
  const all = d?.periods ?? [];
  const platform = asPlatform(f.get("san"));
  const periods = platform ? all.filter((p) => siteCode(p) === platform) : all;
  // Đang có một lô đối soát chờ bấm trên Telegram thì khoá chọn, tránh gửi chồng.
  const waiting = (watch.data ? BATCH_LIVE.includes(watch.data.status) : false) || (batches.data?.rows ?? []).some((b) => b.kind === "settlement" && BATCH_LIVE.includes(b.status));
  const todo = periods.filter((p) => p.confirm_amount != null);
  const matched = periods.filter((p) => p.matched);
  const changes: Change[] = [
    ...todo.filter((p) => banks.has(p.batch_id)).map((p) => ({ type: "bank" as const, batch_id: p.batch_id, amount: p.confirm_amount as number })),
    ...[...adjusts].map((id) => ({ type: "adjust" as const, adjustment_id: id })),
  ];
  const submit = useMutation({
    mutationFn: () => send<{ id: number }>(`${API}/settlement/batch`, "POST", { changes }),
    onSuccess: (r) => {
      setActive(r.id);
      setBanks(new Set());
      setAdjusts(new Set());
      say.ok(`Đã tạo lô #${r.id}. Mở Telegram bấm duyệt để bot ghi sổ.`);
      qc.invalidateQueries({ queryKey: ["settlement", "batches"] });
    },
    onError: say.fail,
  });
  const flip = (set: Set<number>, id: number, on: boolean) => { const n = new Set(set); if (on) n.add(id); else n.delete(id); return n; };

  return (
    <Page title="Đối soát tiền sàn trả" about="Mỗi lần Shopee hoặc TikTok chuyển hoa hồng là một đợt. So số sàn báo với tiền thật về tài khoản; khớp rồi thì tiền hoàn mới vào ví khách."
      action={<Segments label="Chọn sàn" value={platform} onChange={(v) => { setBanks(new Set()); f.set({ san: v || null }); }} items={PLATFORMS.map((p) => ({ ...p, count: p.value ? all.filter((x) => siteCode(x) === p.value).length : undefined }))} />}
    >
      {q.isPending ? (
        <Card><Loading rows={6} /></Card>
      ) : q.isError || !d ? (
        <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
            <Tile label="Chờ anh xác nhận tiền về" value={todo.length ? vnd(sum(todo, (p) => p.confirm_amount)) : "0đ"} note={todo.length ? `${todo.length} đợt` : "Không còn đợt nào chờ"} />
            <Tile label="Đã về tài khoản và khớp" value={vnd(sum(matched, (p) => p.received))} note={`${matched.length} đợt`} tone="good" />
            <Tile label="Trong đó là tiền hoàn của khách" value={vnd(sum(matched, (p) => p.customer))} />
            <Tile label="Trong đó là phần anh" value={vnd(sum(matched, (p) => p.owner))} />
          </div>

          {active != null && watch.data ? <BatchCard b={watch.data} /> : null}

          {todo.length ? (
            <Card>
              <CardHead title="Việc cần làm: xác nhận tiền đã về" hint="Mở sao kê ngân hàng. Thấy đúng số tiền thì tick, rồi gửi duyệt một lần ở thanh cuối trang." />
              <ul>
                {todo.map((p) => (
                  <li key={p.batch_id} className={cn("flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line px-5 py-3.5 first:border-t-0", banks.has(p.batch_id) && "bg-leaf-soft/40")}>
                    <div className="min-w-0 flex-1 basis-64">
                      <p className="text-[15.5px] font-extrabold">{site(p)} chuyển {vnd(p.confirm_amount)}</p>
                      <p className="text-[13.5px] text-muted wrap-anywhere">Đợt #{p.batch_id} · {month(p.period)}{p.payment_ref ? ` · mã ${p.payment_ref}` : ""} · {p.status_label.toLowerCase()}</p>
                    </div>
                    <Tick checked={banks.has(p.batch_id)} disabled={waiting} onChange={(on) => setBanks((s) => flip(s, p.batch_id, on))}>Tiền đã về tài khoản, đúng {vnd(p.confirm_amount)}</Tick>
                  </li>
                ))}
              </ul>
              {waiting ? <p className="border-t border-line bg-warn-soft px-5 py-2.5 text-[14px] font-semibold text-warn">Đang có một lô chờ anh bấm trên Telegram, xử lý xong lô đó rồi mới chọn tiếp được.</p> : null}
            </Card>
          ) : null}

          {d.adjustments.length ? (
            <Card>
              <CardHead title="Hoa hồng bị sàn sửa sau khi đã vào đợt" hint="Tick để đóng khoản điều chỉnh sau khi anh đã xem." />
              <ul>
                {d.adjustments.map((a) => (
                  <li key={a.id} className="flex flex-wrap items-center gap-x-5 gap-y-1 border-t border-line px-5 py-3 first:border-t-0">
                    <Tick checked={adjusts.has(a.id)} disabled={waiting} onChange={(on) => setAdjusts((s) => flip(s, a.id, on))}>
                      <span className="font-mono text-[13.5px]">{a.order}</span>
                    </Tick>
                    <p className="text-[14.5px]">{vnd(a.old)} → <b className="tnum">{vnd(a.new)}</b> · thấy {whenIso(a.detected_at)}</p>
                    <b className={cn("tnum ml-auto text-[15.5px]", a.delta < 0 ? "text-danger" : "text-leaf-deep")}>{a.delta > 0 ? "tăng " : "giảm "}{vnd(Math.abs(a.delta))}</b>
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}

          <Card>
            <CardHead title={platform ? `Mọi đợt ${siteName(platform)} đã chuyển` : "Mọi đợt sàn đã chuyển"} hint="Mới nhất ở trên. Bấm một đợt để xem chứng từ và từng đơn." />
            {periods.length === 0 ? (
              <Empty title="Chưa có đợt nào">Đợt đầu tiên hiện ở đây khi anh nhập báo cáo thanh toán của sàn vào bot.</Empty>
            ) : (
              <ul>
                {periods.map((p) => {
                  const cuts = p.fee == null && p.tax == null ? null : (p.fee ?? 0) + (p.tax ?? 0);
                  return (
                    <li key={p.batch_id} className="border-t border-line first:border-t-0">
                      <button type="button" onClick={() => setOpenId(p.batch_id)} className="grid w-full gap-x-5 gap-y-2 px-5 py-3.5 text-left hover:bg-paper xl:grid-cols-[minmax(0,1.1fr)_minmax(0,2.4fr)_20px] xl:items-center">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-[15.5px] font-extrabold">{site(p)} · {month(p.period)}</span>
                            <Badge tone={tone(p.status)}>{p.status_label}</Badge>
                          </div>
                          <p className="text-[13.5px] text-muted wrap-anywhere">Đợt #{p.batch_id}{p.payment_ref ? ` · mã ${p.payment_ref}` : ""}</p>
                        </div>
                        <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-[14px] sm:grid-cols-3 lg:grid-cols-6">
                          {([
                            ["Hoa hồng", vnd(p.commission)],
                            ["Phí và thuế", cuts == null ? "—" : `−${vnd(cuts)}`],
                            ["Sàn chuyển", vnd(p.payout)],
                            ["Về tài khoản", p.received == null ? "chưa xác nhận" : vnd(p.received)],
                            ["Của khách", vnd(p.customer)],
                            ["Phần anh", p.owner == null ? "chưa tính được" : vnd(p.owner)],
                          ] as const).map(([k, v]) => (
                            <div key={k} className="min-w-0">
                              <dt className="text-[12.5px] text-muted">{k}</dt>
                              <dd className="tnum font-bold">{v}</dd>
                            </div>
                          ))}
                        </dl>
                        <ChevronRight size={18} className="hidden text-muted xl:block" aria-hidden />
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>

          <Card>
            <CardHead title="Nhật ký đối soát" hint="30 việc gần nhất." />
            {d.history.length === 0 ? <Empty title="Chưa có việc nào" /> : (
              <ul className="max-h-96 overflow-y-auto">
                {d.history.map((h, i) => (
                  <li key={i} className="flex flex-wrap items-baseline gap-x-3 border-t border-line px-5 py-2 text-[14.5px] first:border-t-0">
                    <span className="tnum w-36 shrink-0 text-[13.5px] text-muted">{whenIso(h.at)}</span>
                    <span className="min-w-0 flex-1">{h.batch_id != null ? `Đợt #${h.batch_id}: ` : ""}{h.action}</span>
                    <span className="text-[13.5px] text-muted">{h.actor}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}

      {changes.length ? (
        <>
          <div className="h-20" aria-hidden />
          <div className="fixed inset-x-0 bottom-[var(--tab)] z-30 border-t border-navy-2 bg-navy px-4 py-3 text-white lg:left-[272px]" role="region" aria-label="Việc đã chọn">
            <div className="mx-auto flex max-w-[1180px] flex-wrap items-center justify-between gap-3">
              <p className="font-bold">Đã chọn {changes.length} việc</p>
              <div className="flex gap-2">
                <Button tone="ghost" className="!text-[#d6ebe2] hover:!bg-navy-2" onClick={() => { setBanks(new Set()); setAdjusts(new Set()); }}>Bỏ chọn</Button>
                <Button busy={submit.isPending} disabled={waiting} onClick={() => submit.mutate()}>
                  <Send size={17} aria-hidden /> Gửi duyệt qua Telegram
                </Button>
              </div>
            </div>
          </div>
        </>
      ) : null}

      <PeriodDrawer id={openId} onClose={() => setOpenId(null)} />
    </Page>
  );
}
