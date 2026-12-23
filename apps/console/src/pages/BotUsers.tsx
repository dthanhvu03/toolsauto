import { useCallback } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { get } from "@/lib/api";
import { agoIso, num, vnd, whenIso } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Card, CardHead } from "@/ui/Card";
import { Pager } from "@/ui/Pager";
import { SearchBox } from "@/ui/SearchBox";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";

type BotKey = "cashbot_tg" | "cashbot_zalo" | "ai_store";
type Summary = { bot: BotKey | "all"; label: string; total: number; new_24h: number; new_7d: number; active_7d: number; buyers: number; available?: boolean };
type Person = { bot: BotKey; user_id: number; name: string; joined_at: string | null; last_seen_at: string | null; last_used_at: string | null; source: string; uses: number; orders: number; active: boolean; balance: number | null; spent: number | null };
type Report = { generated_at: string; active_days: number; bots: Summary[]; total: Summary; sources: Record<BotKey, { source: string; count: number }[]>; matched: number; page: number; per_page: number; people: Person[]; errors: string[] };

const PER_PAGE = 25;

function BotCard({ s, days }: { s: Summary; days: number }) {
  if (s.available === false) {
    return (
      <div className="rounded-2xl border border-line bg-card p-5 shadow-card">
        <p className="text-[16px] font-extrabold">{s.label}</p>
        <p className="mt-2 text-[14px] font-semibold text-warn">Chưa đọc được dữ liệu của bot này.</p>
      </div>
    );
  }
  return (
    <div className="rounded-2xl border border-line bg-card p-5 shadow-card">
      <p className="text-[16px] font-extrabold">{s.label}</p>
      <p className="tnum mt-2 text-[32px] font-extrabold leading-none tracking-tight">{num(s.total)}</p>
      <p className="mt-1 text-[13.5px] text-muted">khách đã bấm bắt đầu</p>
      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 text-[14px]">
        {[
          ["Mới 24 giờ", s.new_24h],
          ["Mới 7 ngày", s.new_7d],
          [`Còn dùng trong ${days} ngày`, s.active_7d],
          ["Đã có đơn", s.buyers],
        ].map(([label, value]) => (
          <div key={label as string}>
            <dt className="text-muted">{label}</dt>
            <dd className="tnum text-[17px] font-extrabold">{num(value as number)}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export function BotUsers() {
  const f = useFilters();
  const bot = f.get("loc");
  const text = f.get("tim");
  const q = useQuery({
    queryKey: ["bot-users", bot, text, f.page],
    queryFn: () => get<Report>(`/bot-users/api/report?${new URLSearchParams({ q: text, bot, page: String(f.page), per_page: String(PER_PAGE), summary_only: "false" })}`),
    placeholderData: keepPreviousData,
  });
  const onSearch = useCallback((v: string) => f.set({ tim: v }), [f.set]);
  const d = q.data;

  return (
    <Page title="Khách các bot" about={d ? `Ai đang dùng Cashbot và AI Store. Số liệu lúc ${whenIso(d.generated_at)}.` : "Ai đang dùng Cashbot và AI Store."}>
      {q.isPending ? (
        <Card><Loading rows={6} /></Card>
      ) : q.isError || !d ? (
        <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
      ) : (
        <>
          {d.errors.length ? (
            <ul className="space-y-1 rounded-2xl bg-warn-soft px-5 py-3 text-[14px] font-semibold text-warn">
              {d.errors.map((e) => <li key={e} className="wrap-anywhere">{e}</li>)}
            </ul>
          ) : null}

          <div className="grid gap-4 md:grid-cols-3">
            {d.bots.map((s) => <BotCard key={s.bot} s={s} days={d.active_days} />)}
          </div>

          <Card>
            <CardHead title="Khách biết tới bot từ đâu" hint="Đếm theo đường dẫn khách bấm vào lần đầu." />
            <div className="grid gap-x-8 gap-y-4 p-5 md:grid-cols-3">
              {d.bots.map((s) => {
                const rows = (s.bot !== "all" && d.sources[s.bot]) || [];
                const top = Math.max(1, ...rows.map((r) => r.count));
                return (
                  <div key={s.bot} className="min-w-0">
                    <p className="mb-2 text-[14px] font-extrabold">{s.label}</p>
                    {rows.length === 0 ? (
                      <p className="text-[14px] text-muted">Chưa có dữ liệu nguồn.</p>
                    ) : (
                      <ul className="space-y-1.5">
                        {rows.slice(0, 6).map((r) => (
                          <li key={r.source} className="grid grid-cols-[minmax(0,1fr)_70px_44px] items-center gap-2 text-[14px]">
                            <span className="truncate" title={r.source}>{r.source || "Không rõ"}</span>
                            <span className="h-2 overflow-hidden rounded-full bg-soft" aria-hidden><span className="block h-full rounded-full bg-water" style={{ width: `${(r.count / top) * 100}%` }} /></span>
                            <span className="tnum text-right font-bold">{num(r.count)}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                );
              })}
            </div>
          </Card>

          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
              <Segments label="Lọc theo bot" value={bot} onChange={(v) => f.set({ loc: v })} items={[{ value: "", label: "Tất cả", count: d.total.total }, ...d.bots.map((s) => ({ value: s.bot, label: s.label, count: s.total }))]} />
              <SearchBox label="Tìm khách" placeholder="Tìm theo tên hoặc mã khách" value={text} onSearch={onSearch} />
            </div>
            {d.people.length === 0 ? (
              <Empty title="Không có khách nào khớp">Thử bỏ bộ lọc hoặc đổi chữ tìm.</Empty>
            ) : (
              <>
                <ul className={q.isPlaceholderData ? "opacity-60" : undefined}>
                  {d.people.map((p) => (
                    <li key={`${p.bot}-${p.user_id}`} className="grid gap-x-4 gap-y-1 border-t border-line px-5 py-3 first:border-t-0 md:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_auto] md:items-center">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="truncate text-[15.5px] font-extrabold">{p.name || `Khách ${p.user_id}`}</span>
                          <Badge tone="water">{d.bots.find((s) => s.bot === p.bot)?.label ?? p.bot}</Badge>
                          {p.active ? <Badge tone="leaf">Còn dùng</Badge> : p.uses === 0 && p.orders === 0 ? <Badge>Chưa dùng lần nào</Badge> : <Badge>Đã lâu không dùng</Badge>}
                        </div>
                        <p className="mt-0.5 text-[13.5px] text-muted">
                          Mã {p.user_id} · vào {whenIso(p.joined_at)} · dùng gần nhất {agoIso(p.last_used_at ?? p.last_seen_at)}
                          {p.source ? ` · từ ${p.source}` : ""}
                        </p>
                      </div>
                      <p className="text-[14px] text-navy-2">
                        <b className="tnum">{num(p.uses)}</b> lượt dùng · <b className="tnum">{num(p.orders)}</b> đơn
                      </p>
                      <p className="text-[14px] text-navy-2 md:text-right">
                        {p.balance != null ? <>Ví <b className="tnum">{vnd(p.balance)}</b></> : null}
                        {p.spent != null ? <> · đã mua <b className="tnum">{vnd(p.spent)}</b></> : null}
                      </p>
                    </li>
                  ))}
                </ul>
                <Pager total={d.matched} pageSize={PER_PAGE} page={f.page} onPage={(p) => f.set({ trang: p })} unit="khách" />
              </>
            )}
          </Card>
        </>
      )}
    </Page>
  );
}
