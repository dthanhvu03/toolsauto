import { useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Power, RotateCw } from "lucide-react";
import { get, send, type Ok } from "@/lib/api";
import { cn } from "@/lib/cn";
import { jobStatus } from "@/lib/status";
import { num } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge, type Tone } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Copy } from "@/ui/Copy";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { say } from "@/ui/toast";

type App = {
  name: string; label: string; role: string; if_stopped: string; status: string; cpu: number; mem_mb: number;
  uptime_s: number | null; restarts: number; can_start: boolean; can_stop: boolean; can_restart: boolean; group?: string; manage?: string;
};
type Processes = {
  machine: { cpu_pct: number; cpus: number; mem_total_mb: number; mem_used_mb: number; gpu: { name: string; mem_used_mb: number; mem_total_mb: number; util_pct: number } | null };
  apps: App[]; error: string | null; services?: App[]; services_error?: string | null;
};
type Disk = { drive: string; label: string; total_gb: number; used_gb: number; free_gb: number };
type Windows = {
  available: boolean; error: string | null; age_s: number; cpu_pct?: number; cpu_name?: string; cpus?: number; mem_total_mb?: number; mem_used_mb?: number;
  uptime_s?: number | null; disks?: Disk[]; wsl_mem_mb?: number | null; process_count?: number;
  top?: { name: string; label: string; count: number; mem_mb: number; cpu_pct: number | null }[];
};
type Queue = { disk_pct: number; disk_used_gb: number; disk_total_gb: number; disk_label: string; jobs: Record<string, number>; safe_mode?: boolean };
type Act = "start" | "stop" | "restart";

const PROCESSES = ["may-chu", "tien-trinh"] as const;
const QUEUE = ["may-chu", "hang-cho"] as const;
const loadProcesses = () => get<Processes>("/api/admin/processes");

const STATUS: Record<string, { label: string; tone: Tone }> = {
  online: { label: "Đang chạy", tone: "leaf" },
  stopped: { label: "Đã tắt", tone: "quiet" },
  stopping: { label: "Đang tắt", tone: "warn" },
  launching: { label: "Đang bật", tone: "water" },
  errored: { label: "Lỗi", tone: "danger" },
};
const DOING: Record<Act, string> = { start: "Đang bật", stop: "Đang tắt", restart: "Đang khởi động lại" };

const dec = (n: number) => n.toLocaleString("vi-VN", { maximumFractionDigits: 1 });
const gb = (mb: number) => `${dec(mb / 1024)} GB`;
const ram = (mb: number) => (mb >= 1024 ? gb(mb) : `${num(mb)} MB`);
function uptime(s?: number | null) {
  if (s == null) return "";
  if (s < 60) return `${s} giây`;
  if (s < 3600) return `${Math.floor(s / 60)} phút`;
  if (s < 86400) return `${Math.floor(s / 3600)} giờ ${Math.floor((s % 3600) / 60)} phút`;
  return `${Math.floor(s / 86400)} ngày`;
}
const level = (pct: number) => (pct > 85 ? "bg-danger" : pct > 70 ? "bg-warn" : "bg-leaf");

/** Thanh mức dùng: xanh là còn dư, vàng trên 70%, đỏ trên 85%. Con số luôn đứng cạnh nên không dựa riêng vào màu. */
function Meter({ pct, tone }: { pct: number; tone?: string }) {
  return (
    <span className="mt-1.5 block h-1.5 w-full overflow-hidden rounded-full bg-soft" aria-hidden>
      <span className={cn("block h-full rounded-full", tone ?? level(pct))} style={{ width: `${Math.min(100, Math.max(0, pct))}%` }} />
    </span>
  );
}

function Gauge({ label, value, of, pct, note }: { label: string; value: ReactNode; of?: string; pct?: number; note?: ReactNode }) {
  return (
    <div className="rounded-2xl border border-line bg-card p-4 shadow-card">
      <p className="text-[13.5px] font-bold text-muted">{label}</p>
      <p className="tnum mt-1 text-[22px] font-extrabold leading-tight tracking-tight">{value}{of ? <span className="text-[14px] font-normal text-muted"> / {of}</span> : null}</p>
      {pct != null ? <Meter pct={pct} /> : null}
      {note ? <p className="mt-1.5 text-[13.5px] text-muted">{note}</p> : null}
    </div>
  );
}

function notices(p: Processes, w: Windows): { tone: "danger" | "warn"; text: string }[] {
  const out: { tone: "danger" | "warn"; text: string }[] = [];
  if (w.available && w.mem_total_mb) {
    const used = w.mem_used_mb ?? 0;
    if ((used / w.mem_total_mb) * 100 > 85) out.push({ tone: "danger", text: `RAM Windows chỉ còn ${gb(w.mem_total_mb - used)}. Máy chậm thì đóng bớt Chrome hoặc Cursor.` });
  }
  for (const d of w.disks ?? []) {
    const free = (d.free_gb / d.total_gb) * 100;
    if (free < 10) out.push({ tone: "warn", text: `Ổ ${d.drive} chỉ còn ${dec(d.free_gb)} GB trống (${Math.round(free)}%).` });
  }
  const wsl = (p.machine.mem_used_mb / p.machine.mem_total_mb) * 100;
  if (wsl > 85) out.push({ tone: "danger", text: `RAM WSL đã dùng ${Math.round(wsl)}%.` });
  for (const a of p.apps.filter((x) => x.status === "errored")) out.push({ tone: "danger", text: `${a.label} (${a.name}) đang lỗi.` });
  for (const s of (p.services ?? []).filter((x) => x.status !== "online")) out.push({ tone: "danger", text: `${s.label} không chạy. Lệnh khởi động lại: ${s.manage ?? "xem bên dưới"}` });
  for (const e of [p.error, p.services_error, w.available ? null : w.error]) if (e) out.push({ tone: "warn", text: e });
  return out;
}

function Health({ p, w, queue }: { p?: Processes; w?: Windows; queue?: Queue }) {
  const win = w?.available ? w : undefined;
  const m = p?.machine;
  const worst = win ? [...(win.disks ?? [])].sort((a, b) => a.free_gb / a.total_gb - b.free_gb / b.total_gb)[0] : undefined;
  const list = p && w ? notices(p, w) : null;
  const none = <span className="text-muted">—</span>;
  return (
    <>
      <div className={cn("rounded-2xl px-4 py-3 text-[14.5px]", !list ? "bg-soft text-muted" : list.length ? "bg-warn-soft" : "bg-leaf-soft text-leaf-deep")} role="status">
        {!list ? "Đang kiểm tra máy…" : list.length === 0 ? (
          <p className="flex items-center gap-2 font-bold"><CircleCheck size={18} aria-hidden /> Mọi thứ ổn: không có tiến trình lỗi, RAM và ổ đĩa còn dư.</p>
        ) : (
          <ul className="space-y-1.5">
            {list.map((it) => (
              <li key={it.text} className={cn("flex items-start gap-2 wrap-anywhere", it.tone === "danger" ? "font-bold text-danger" : "text-warn")}>
                <CircleAlert size={18} className="mt-0.5 shrink-0" aria-hidden /> {it.text}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-3">
        <Gauge label="RAM Windows" value={win ? gb(win.mem_used_mb ?? 0) : none} of={win ? gb(win.mem_total_mb ?? 0) : undefined}
          pct={win?.mem_total_mb ? ((win.mem_used_mb ?? 0) / win.mem_total_mb) * 100 : undefined}
          note={win ? (win.wsl_mem_mb != null ? `Trong đó WSL giữ ${gb(win.wsl_mem_mb)}` : undefined) : w ? "Không đọc được" : "Đang đọc…"} />
        <Gauge label="CPU Windows" value={win ? `${Math.round(win.cpu_pct ?? 0)}%` : none} pct={win?.cpu_pct} note={win ? `${win.cpus} luồng, tính cả WSL` : undefined} />
        <Gauge label="Ổ đĩa đầy nhất" value={worst ? `${worst.drive} còn ${dec(worst.free_gb)} GB` : none} pct={worst ? (worst.used_gb / worst.total_gb) * 100 : undefined}
          note={queue ? `Ổ của WSL còn ${dec(queue.disk_total_gb - queue.disk_used_gb)} GB` : undefined} />
        <Gauge label="RAM WSL" value={m ? gb(m.mem_used_mb) : none} of={m ? gb(m.mem_total_mb) : undefined} pct={m ? (m.mem_used_mb / m.mem_total_mb) * 100 : undefined}
          note={p ? `${p.apps.filter((a) => a.status === "online").length}/${p.apps.length} tiến trình PM2 đang chạy` : undefined} />
        <Gauge label="CPU WSL" value={m ? `${Math.round(m.cpu_pct)}%` : none} pct={m?.cpu_pct} note={m ? `${m.cpus} nhân. Dựng video thì tăng vọt` : undefined} />
        <Gauge label="Card đồ hoạ" value={m?.gpu ? gb(m.gpu.mem_used_mb) : m ? "Không thấy" : none} of={m?.gpu ? gb(m.gpu.mem_total_mb) : undefined}
          pct={m?.gpu ? (m.gpu.mem_used_mb / m.gpu.mem_total_mb) * 100 : undefined} note={m?.gpu ? `${m.gpu.name}, đang dùng ${m.gpu.util_pct}%` : undefined} />
      </div>
    </>
  );
}

function Row({ a, total, doing, onAct }: { a: App; total: number; doing?: Act; onAct?: (a: App, act: Act) => void }) {
  const st = STATUS[a.status] ?? { label: a.status, tone: "quiet" as Tone };
  const on = a.status === "online";
  return (
    <li className="grid gap-x-4 gap-y-2 border-t border-line px-5 py-3 first:border-t-0 lg:grid-cols-[minmax(0,1.7fr)_9rem_minmax(0,1fr)_auto] lg:items-center">
      <div className="min-w-0">
        <p className="flex flex-wrap items-baseline gap-x-2 text-[15px] font-extrabold">{a.label} {a.label !== a.name ? <span className="text-[12.5px] font-normal text-muted">{a.name}</span> : null}</p>
        {a.role ? <p className="text-[13.5px] text-muted wrap-anywhere">{a.role}</p> : null}
      </div>
      <div>
        <Badge tone={doing ? "water" : st.tone}>{doing ? `${DOING[doing]}…` : st.label}</Badge>
        {on ? <p className="mt-1 text-[12.5px] text-muted">chạy {uptime(a.uptime_s)}{a.restarts ? ` · đã khởi động lại ${a.restarts} lần` : ""}</p> : null}
      </div>
      <div className="min-w-0 text-[13.5px]">
        {on ? (<><p className="tnum">RAM <b>{ram(a.mem_mb)}</b> · CPU <b>{dec(a.cpu)}%</b></p><Meter pct={(a.mem_mb / total) * 100} tone={a.mem_mb >= 1024 ? "bg-warn" : "bg-water"} /></>) : <p className="text-muted wrap-anywhere">{a.if_stopped}</p>}
      </div>
      {onAct ? (
        <div className="flex flex-wrap gap-2 lg:w-[15.5rem] lg:justify-end">
          {a.can_start ? <Button size="sm" tone="soft" disabled={!!doing} onClick={() => onAct(a, "start")}><Power size={14} aria-hidden /> Bật</Button> : null}
          {a.can_stop ? <Button size="sm" tone="danger" disabled={!!doing} onClick={() => onAct(a, "stop")}><Power size={14} aria-hidden /> Tắt</Button> : null}
          {a.can_restart ? <Button size="sm" tone="ghost" disabled={!!doing} onClick={() => onAct(a, "restart")}><RotateCw size={14} aria-hidden /> Khởi động lại</Button> : null}
        </div>
      ) : null}
    </li>
  );
}

function ProcessList({ q }: { q: ReturnType<typeof useQuery<Processes>> }) {
  const qc = useQueryClient();
  const [doing, setDoing] = useState<Record<string, Act>>({});
  const [ask, setAsk] = useState<{ a: App; act: Act } | null>(null);
  const clear = (name: string) => setDoing((d) => { const next = { ...d }; delete next[name]; return next; });
  // Lệnh chạy tách khỏi web: hỏi lại 2 giây một lần tới khi trạng thái đổi, quá 60 giây thì thôi chờ.
  const settle = (name: string, act: Act, startedAt: number, n = 0) => window.setTimeout(async () => {
    const fresh = await qc.fetchQuery({ queryKey: PROCESSES, queryFn: loadProcesses }).catch(() => null);
    const app = fresh?.apps.find((x) => x.name === name);
    const done = !app || (act === "stop" && app.status === "stopped") || (act === "start" && app.status === "online")
      || (act === "restart" && app.status === "online" && (app.uptime_s ?? 1e9) < (Date.now() - startedAt) / 1000 + 5);
    if (done) clear(name);
    else if (n >= 30) { clear(name); say.fail(new Error(`${name}: 60 giây chưa thấy đổi trạng thái. Xem lại bảng hoặc nhật ký.`)); }
    else settle(name, act, startedAt, n + 1);
  }, 2000);
  const run = useMutation({
    mutationFn: ({ a, act }: { a: App; act: Act }) => send<Ok>(`/api/admin/processes/${encodeURIComponent(a.name)}/${act}`, "POST"),
    onSuccess: (_r, { a, act }) => { say.ok(`Đã gửi lệnh ${act === "start" ? "bật" : act === "stop" ? "tắt" : "khởi động lại"} «${a.label}».`); setDoing((d) => ({ ...d, [a.name]: act })); settle(a.name, act, Date.now()); },
    onError: say.fail,
  });
  const onAct = (a: App, act: Act) => (act === "start" ? run.mutate({ a, act }) : setAsk({ a, act }));

  if (q.isPending) return <Card><Loading rows={6} /></Card>;
  if (q.isError) return <Card><Failed error={q.error} retry={q.refetch} /></Card>;
  const d = q.data;
  const groups = new Map<string, App[]>();
  for (const s of d.services ?? []) groups.set(s.group || s.name, [...(groups.get(s.group || s.name) ?? []), s]);
  return (
    <>
      <Card>
        <CardHead title="Tiến trình của tool (PM2)" hint="Bật, tắt ở đây được giữ lại khi máy khởi động lại. Số liệu tự cập nhật 5 giây một lần." />
        {d.error ? <p className="border-t border-line bg-warn-soft px-5 py-3 text-[14px] text-warn">{d.error}</p> : null}
        {d.apps.length ? <ul className="border-t border-line">{d.apps.map((a) => <Row key={a.name} a={a} total={d.machine.mem_total_mb} doing={doing[a.name]} onAct={onAct} />)}</ul> : <Empty title="Không đọc được tiến trình nào" />}
      </Card>

      <Card>
        <CardHead title="Hai bot bán hàng (systemd)" hint="Chỉ xem. Khởi động lại bằng lệnh ghi ở từng bot, chạy trong cửa sổ dòng lệnh của máy." />
        {d.services_error ? <p className="border-t border-line bg-warn-soft px-5 py-3 text-[14px] text-warn">{d.services_error}</p> : null}
        {[...groups].map(([group, rows]) => {
          const down = rows.filter((r) => r.status !== "online").length;
          return (
            <section key={group} className="border-t border-line">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 bg-paper px-5 py-2.5">
                <h3 className="text-[14.5px] font-extrabold">{group}</h3>
                <Badge tone={down ? "danger" : "leaf"}>{down ? `${down} tiến trình không chạy` : "Đang chạy đủ"}</Badge>
                {rows[0].manage ? (
                  <span className="flex min-w-0 items-center gap-1 sm:ml-auto">
                    <code className="min-w-0 rounded-lg bg-soft px-2 py-1 text-[12.5px] text-navy wrap-anywhere">{rows[0].manage}</code>
                    <Copy value={rows[0].manage} what="lệnh khởi động lại" />
                  </span>
                ) : null}
              </div>
              <ul className="border-t border-line">{rows.map((a) => <Row key={a.name} a={a} total={d.machine.mem_total_mb} />)}</ul>
            </section>
          );
        })}
      </Card>

      <Confirm open={!!ask} onClose={() => setAsk(null)} busy={run.isPending} tone={ask?.act === "stop" ? "danger" : "leaf"} cancel="Thôi"
        title={ask ? `${ask.act === "stop" ? "Tắt" : "Khởi động lại"} «${ask.a.label}»?` : ""} action={ask?.act === "stop" ? "Tắt" : "Khởi động lại"}
        onConfirm={() => { if (ask) run.mutate(ask); setAsk(null); }}>
        {ask?.act === "stop" ? <p>Tắt thì: {ask.a.if_stopped || "tiến trình này ngừng chạy"}.</p>
          : ask?.a.name === "Web_Dashboard" ? <p>Trang web này mất kết nối vài giây rồi tự chạy lại.</p>
          : <p>Việc đang chạy dở trong tiến trình này sẽ bị ngắt và chạy lại từ đầu.</p>}
      </Confirm>
    </>
  );
}

function WindowsHost({ q }: { q: ReturnType<typeof useQuery<Windows>> }) {
  if (q.isPending) return <Card><Loading rows={6} /></Card>;
  if (q.isError) return <Card><Failed error={q.error} retry={q.refetch} /></Card>;
  const w = q.data;
  if (!w.available) return <Card><Empty title="Không đọc được máy Windows">{w.error}</Empty></Card>;
  const top = w.top ?? [];
  const max = Math.max(1, ...top.map((p) => p.mem_mb));
  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <Card>
        <CardHead title="Chương trình tốn RAM nhất" hint="Chỉ xem. Gộp theo tên chương trình, tự cập nhật 10 giây một lần." />
        <ul className="border-t border-line">
          {top.map((p) => {
            const wsl = ["vmmemwsl", "vmmem"].includes(p.name.toLowerCase());
            return (
              <li key={p.name} className={cn("grid gap-x-4 gap-y-1 border-t border-line px-5 py-2.5 first:border-t-0 sm:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] sm:items-center", wsl && "bg-leaf-soft/50")}>
                <p className="min-w-0 text-[15px] font-bold wrap-anywhere">{p.label} <span className="text-[12.5px] font-normal text-muted">{p.name !== p.label ? p.name : ""}{p.count > 1 ? ` ×${p.count}` : ""}</span></p>
                <div className="min-w-0 text-[13.5px]">
                  <p className="tnum">RAM <b>{ram(p.mem_mb)}</b>{!wsl && p.cpu_pct != null ? <> · CPU <b>{dec(p.cpu_pct)}%</b></> : null}</p>
                  <Meter pct={(p.mem_mb / max) * 100} tone={p.mem_mb >= 1024 ? "bg-warn" : "bg-water"} />
                </div>
              </li>
            );
          })}
        </ul>
      </Card>
      <Card>
        <CardHead title="Ổ đĩa Windows" hint={`${w.cpu_name ?? ""} · máy bật ${uptime(w.uptime_s)} · ${num(w.process_count ?? 0)} tiến trình`} />
        <ul className="border-t border-line">
          {(w.disks ?? []).map((d) => {
            const free = (d.free_gb / d.total_gb) * 100;
            return (
              <li key={d.drive} className="border-t border-line px-5 py-3 first:border-t-0">
                <p className="flex flex-wrap items-baseline justify-between gap-x-3 text-[14.5px]"><b>{d.drive} <span className="font-normal text-muted">{d.label}</span></b>
                  <span className={cn("tnum text-[13.5px]", free < 10 ? "font-bold text-danger" : "text-muted")}>còn {dec(d.free_gb)} / {dec(d.total_gb)} GB</span></p>
                <Meter pct={100 - free} tone={free < 10 ? "bg-danger" : free < 20 ? "bg-warn" : "bg-leaf"} />
              </li>
            );
          })}
        </ul>
      </Card>
    </div>
  );
}

type QueueAct = { url: string; title: string; body: string; action: string; done: (count?: number) => string; tone?: "danger" | "leaf" };
const QUEUE_ACTS: Record<string, QueueAct> = {
  retry: { url: "retry-failed", title: "Chạy lại các bài lỗi?", action: "Chạy lại", tone: "leaf", body: "Mọi bài đang ở trạng thái lỗi được đưa về hàng chờ. Bài nào đã có bản khác đang chờ hoặc đã đăng cho cùng video và cùng page thì bỏ qua.", done: (n) => `Đã đưa ${num(n ?? 0)} bài lỗi về hàng chờ.` },
  stuck: { url: "cancel-stuck", title: "Huỷ các bài bị kẹt?", action: "Huỷ bài kẹt", body: "Bài đang chạy mà hơn 10 phút không có tín hiệu sẽ bị đánh dấu lỗi. Sau đó có thể bấm «Chạy lại bài lỗi».", done: (n) => `Đã huỷ ${num(n ?? 0)} bài kẹt.` },
  pause: { url: "worker/pause", title: "Tạm dừng đăng bài?", action: "Tạm dừng", body: "Tiến trình đăng bài ngừng nhận bài mới cho tới khi anh bấm «Chạy tiếp». Bài trong hàng chờ vẫn giữ nguyên.", done: () => "Đã tạm dừng đăng bài." },
  resume: { url: "worker/resume", title: "Cho đăng bài chạy tiếp?", action: "Chạy tiếp", tone: "leaf", body: "Tiến trình đăng bài nhận lại bài trong hàng chờ.", done: () => "Đã cho đăng bài chạy tiếp." },
  safe: { url: "worker/safe-mode", title: "Đổi chế độ chạy thử?", action: "Đổi chế độ", body: "Khi bật, bot không gửi bài mới nào lên Buffer. Bài đã hẹn từ trước vẫn đăng đúng giờ, và nút «Đăng ngay» trên Telegram vẫn đăng thật.", done: () => "Đã đổi chế độ chạy thử." },
};

function PostQueue({ q }: { q: ReturnType<typeof useQuery<Queue>> }) {
  const qc = useQueryClient();
  const [ask, setAsk] = useState<string | null>(null);
  const run = useMutation({
    mutationFn: (key: string) => send<Ok & { count?: number }>(`/api/admin/syspanel/${QUEUE_ACTS[key].url}`, "POST").then((r) => ({ r, key })),
    onSuccess: ({ r, key }) => { say.ok(QUEUE_ACTS[key].done(r.count)); qc.invalidateQueries({ queryKey: QUEUE }); },
    onError: say.fail,
  });
  if (q.isPending) return <Card><Loading rows={4} /></Card>;
  if (q.isError) return <Card><Failed error={q.error} retry={q.refetch} /></Card>;
  const jobs = Object.entries(q.data.jobs).sort((a, b) => b[1] - a[1]);
  const total = jobs.reduce((s, [, n]) => s + n, 0);
  const act = ask ? QUEUE_ACTS[ask] : null;
  return (
    <>
      <Card>
        <CardHead title={`Bài đăng theo trạng thái (${num(total)})`} hint="Hàng chờ của luồng đăng bài cũ. Bài hẹn qua Buffer xem ở màn Lịch đăng. Tự cập nhật 15 giây một lần." />
        {total === 0 ? <Empty title="Hàng chờ trống" /> : (
          <ul className="grid gap-3 border-t border-line p-5 sm:grid-cols-2 xl:grid-cols-4">
            {jobs.map(([st, n]) => (
              <li key={st} className="flex items-center justify-between gap-3 rounded-xl border border-line px-4 py-3">
                <Badge tone={jobStatus(st).tone}>{jobStatus(st).text}</Badge><b className="tnum text-[20px]">{num(n)}</b>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card>
        <CardHead title="Xử lý hàng chờ" hint="Mỗi nút đều hỏi lại trước khi làm." />
        <div className="flex flex-wrap gap-2 border-t border-line p-5">
          <Button tone="soft" onClick={() => setAsk("retry")}>Chạy lại bài lỗi</Button>
          <Button tone="ghost" onClick={() => setAsk("stuck")}>Huỷ bài kẹt</Button>
          <Button tone="ghost" onClick={() => setAsk("pause")}>Tạm dừng đăng bài</Button>
          <Button tone="ghost" onClick={() => setAsk("resume")}>Chạy tiếp</Button>
          <Button tone="ghost" onClick={() => setAsk("safe")}>{q.data.safe_mode == null ? "Đổi chế độ chạy thử" : `Chạy thử: ${q.data.safe_mode ? "đang bật" : "đang tắt"}`}</Button>
        </div>
      </Card>
      <Confirm open={!!act} onClose={() => setAsk(null)} busy={run.isPending} title={act?.title ?? ""} action={act?.action ?? ""} tone={act?.tone ?? "danger"} cancel="Thôi"
        onConfirm={() => { if (ask) run.mutate(ask); setAsk(null); }}>
        <p>{act?.body}</p>
        {ask === "safe" && q.data.safe_mode != null ? <p className="mt-2 font-bold">Chế độ chạy thử {q.data.safe_mode ? "đang bật, bấm là tắt." : "đang tắt, bấm là bật."}</p> : null}
        {ask === "retry" ? <p className="mt-2 font-bold">Đang có {num(q.data.jobs.FAILED ?? 0)} bài ở trạng thái lỗi.</p> : null}
      </Confirm>
    </>
  );
}

const VIEWS = [{ value: "tien-trinh", label: "Tiến trình" }, { value: "may-windows", label: "Máy Windows" }, { value: "hang-cho", label: "Hàng chờ đăng bài" }];

export function Machine() {
  const f = useFilters();
  const view = VIEWS.some((v) => v.value === f.get("xem")) ? f.get("xem") : "tien-trinh";
  const processes = useQuery({ queryKey: PROCESSES, queryFn: loadProcesses, refetchInterval: 5_000 });
  const windows = useQuery({ queryKey: ["may-chu", "windows"], queryFn: () => get<Windows>("/api/admin/processes/windows"), refetchInterval: 10_000 });
  const queue = useQuery({ queryKey: QUEUE, queryFn: () => get<Queue>("/api/admin/syspanel"), refetchInterval: 15_000 });
  return (
    <Page title="Máy chủ" about="Sức khoẻ máy đang chạy tool, các tiến trình bật tắt được, và hàng chờ đăng bài.">
      <Health p={processes.data} w={windows.data} queue={queue.data} />
      <Segments label="Phần đang xem" items={VIEWS} value={view} onChange={(v) => f.set({ xem: v === "tien-trinh" ? "" : v })} />
      {view === "may-windows" ? <WindowsHost q={windows} /> : view === "hang-cho" ? <PostQueue q={queue} /> : <ProcessList q={processes} />}
    </Page>
  );
}
