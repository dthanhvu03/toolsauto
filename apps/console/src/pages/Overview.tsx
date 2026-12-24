import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CalendarClock, CircleAlert, CircleCheck, Film, HardDrive } from "lucide-react";
import { get } from "@/lib/api";
import { jobError } from "@/lib/status";
import { ago, num, when } from "@/lib/time";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Card, CardHead } from "@/ui/Card";
import { Empty, Failed, Loading } from "@/ui/States";

type Channel = { id: string; name: string; ready_waiting: number; no_caption?: number; scheduled: number; next_at: number | null; posted_7d: number };
type FailedJob = { id: number; channel?: string | null; error?: string; finished_at?: number | null };
type Overview = {
  generated_at: number;
  channels: Channel[];
  jobs_24h: Record<string, number>;
  posted_24h: number;
  materials_7d: Record<string, number>;
  failed_open_24h: number;
  failed_jobs: { count: number; latest: FailedJob[] };
  disk: { free_gb: number; total_gb: number; pct: number; pause_below_gb: number; below_pause: boolean };
};

function Figure({ icon, label, value, note, to }: { icon: React.ReactNode; label: string; value: string; note: string; to?: string }) {
  const body = (
    <>
      <div className="flex items-center gap-2 text-[13.5px] font-bold text-muted">
        {icon}
        {label}
      </div>
      <p className="tnum mt-2 text-[26px] font-extrabold sm:text-[34px] leading-none tracking-tight">{value}</p>
      <p className="mt-2 text-[13.5px] text-muted">{note}</p>
    </>
  );
  const cls = "block rounded-2xl border border-line min-w-0 bg-card p-3.5 shadow-card sm:p-5";
  return to ? (
    <Link to={to} className={`${cls} transition-colors hover:border-leaf`}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}

const missing = (c: Channel) => c.no_caption ?? 0;
/** Video xếp lịch được ngay: đã sẵn sàng và có caption. */
const usable = (c: Channel) => c.ready_waiting - missing(c);

/** Việc cần chủ bot để mắt: ổ đĩa sắp đầy, bài đăng lỗi, kênh hết bài. Không có gì thì báo yên. */
function Attention({ data }: { data: Overview }) {
  const dry = data.channels.filter((c) => c.scheduled === 0 && c.ready_waiting === 0);
  const silent = data.channels.filter((c) => missing(c) > 0).sort((a, b) => missing(b) - missing(a));
  const stuck = silent.filter((c) => c.scheduled === 0 && usable(c) === 0);
  const items: { key: string; text: React.ReactNode; to?: string }[] = [];
  if (data.disk.below_pause) {
    items.push({ key: "disk", text: <>Ổ đĩa chỉ còn <b>{data.disk.free_gb} GB</b>, dưới mức {data.disk.pause_below_gb} GB nên tool đang ngưng nhận việc mới.</> });
  }
  const failed = data.failed_open_24h;
  if (failed > 0) {
    items.push({ key: "fail", to: "/lich-dang?loc=FAILED", text: <><b>{num(failed)} bài đăng lỗi</b> trong 24 giờ qua, chưa được xếp lại.</> });
  }
  if (silent.length > 0) {
    items.push({
      key: "caption", to: "/kho-video?loc=READY&caption=thieu",
      text: <><b>{num(silent.reduce((s, c) => s + missing(c), 0))} video chưa có caption</b> nên không tự xếp lịch: {silent.map((c) => `${c.name} (${num(missing(c))})`).join(", ")}.{stuck.length ? <> <b>{stuck.map((c) => c.name).join(", ")}</b> đã hết bài hẹn vì vậy.</> : null}</>,
    });
  }
  if (dry.length > 0) {
    items.push({ key: "dry", to: "/kho-video", text: <><b>{dry.map((c) => c.name).join(", ")}</b> không còn bài nào chờ đăng.</> });
  }

  if (items.length === 0) {
    return (
      <div className="flex items-center gap-3 rounded-2xl bg-navy px-5 py-4 text-white">
        <CircleCheck size={22} className="shrink-0 text-mint" aria-hidden />
        <p className="font-semibold">Mọi thứ đang chạy đều. Không có việc nào cần anh xử lý.</p>
      </div>
    );
  }
  return (
    <ul className="space-y-2">
      {items.map((item) => {
        const row = (
          <>
            <CircleAlert size={20} className="shrink-0" aria-hidden />
            <span className="min-w-0 flex-1">{item.text}</span>
            {item.to ? <ArrowRight size={18} className="shrink-0" aria-hidden /> : null}
          </>
        );
        const cls = "flex items-center gap-3 rounded-2xl bg-warn-soft px-5 py-3.5 text-warn";
        return (
          <li key={item.key}>
            {item.to ? (
              <Link to={item.to} className={`${cls} hover:bg-[#f6e6b4]`}>
                {row}
              </Link>
            ) : (
              <div className={cls}>{row}</div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function Channels({ rows }: { rows: Channel[] }) {
  if (rows.length === 0) {
    return <Empty title="Chưa có kênh nào">Thêm key Buffer ở mục «Kênh & key Buffer» để tool biết đăng lên đâu.</Empty>;
  }
  const top = Math.max(1, ...rows.map((r) => r.posted_7d));
  return (
    <>
    <ul className="sm:hidden">
      {rows.map((c) => (
        <li key={c.id} className="border-t border-line px-5 py-3 first:border-t-0">
          <div className="flex items-baseline justify-between gap-3">
            <b className="min-w-0 wrap-anywhere">{c.name}</b>
            {c.next_at ? <span className="shrink-0 text-[13.5px] text-muted">bài tới {when(c.next_at)}</span> : <Badge tone="warn">Chưa có bài nào</Badge>}
          </div>
          <p className="tnum mt-0.5 text-[13.5px] text-muted"><b className="text-ink">{num(c.scheduled)}</b> đã hẹn · <b className="text-ink">{num(usable(c))}</b> chờ xếp · {c.no_caption ? <><b className="text-warn">{num(c.no_caption)}</b> thiếu caption · </> : null}<b className="text-ink">{num(c.posted_7d)}</b> đăng 7 ngày</p>
        </li>
      ))}
    </ul>
    <div className="hidden overflow-x-auto sm:block">
      <table className="w-full min-w-[720px] text-left">
        <thead>
          <tr className="text-[12.5px] font-extrabold uppercase tracking-[0.06em] text-muted">
            <th className="px-5 py-3">Kênh</th>
            <th className="px-3 py-3">Bài đăng kế tiếp</th>
            <th className="px-3 py-3 text-right">Đã xếp lịch</th>
            <th className="px-3 py-3 text-right">Chờ xếp lịch</th>
            <th className="px-3 py-3 text-right">Thiếu caption</th>
            <th className="px-5 py-3">Đã đăng 7 ngày</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((c) => (
            <tr key={c.id} className="border-t border-line">
              <th scope="row" className="px-5 py-3.5 text-[15.5px] font-extrabold">{c.name}</th>
              <td className="px-3 py-3.5">{c.next_at ? when(c.next_at) : <Badge tone="warn">Chưa có bài nào</Badge>}</td>
              <td className="tnum px-3 py-3.5 text-right font-bold">{num(c.scheduled)}</td>
              <td className="tnum px-3 py-3.5 text-right font-bold">{num(usable(c))}</td>
              <td className="tnum px-3 py-3.5 text-right font-bold">{c.no_caption ? <Badge tone="warn">{num(c.no_caption)}</Badge> : <span className="font-normal text-muted">0</span>}</td>
              <td className="px-5 py-3.5">
                <div className="flex items-center gap-3">
                  <div className="h-2 min-w-16 flex-1 overflow-hidden rounded-full bg-soft" aria-hidden>
                    <div className="h-full rounded-full bg-leaf" style={{ width: `${(c.posted_7d / top) * 100}%` }} />
                  </div>
                  <span className="tnum w-8 text-right font-bold">{num(c.posted_7d)}</span>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    </>
  );
}

export function Overview() {
  const q = useQuery({ queryKey: ["overview"], queryFn: () => get<Overview>("/api/admin/overview"), refetchInterval: 60_000 });
  const d = q.data;

  return (
    <Page title="Tổng quan" about={d ? `Số liệu cập nhật ${ago(d.generated_at)}, tự làm mới mỗi phút.` : "Việc cần xem hôm nay và tình hình từng kênh."}>
      {q.isPending ? (
        <Card><Loading rows={6} /></Card>
      ) : q.isError || !d ? (
        <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
      ) : (
        <>
          <Attention data={d} />

          <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
            <Figure icon={<CalendarClock size={17} aria-hidden />} label="Đã đăng 24 giờ" value={num(d.posted_24h)} note={d.failed_open_24h ? `${num(d.failed_open_24h)} bài lỗi cần xem` : "Không có bài lỗi cần xem"} to="/lich-dang?loc=DONE" />
            <Figure icon={<CalendarClock size={17} aria-hidden />} label="Đang chờ tới giờ" value={num(d.channels.reduce((s, c) => s + c.scheduled, 0))} note="Bài đã nằm trên Buffer" to="/lich-dang" />
            <Figure icon={<Film size={17} aria-hidden />} label="Video về 7 ngày" value={num(Object.values(d.materials_7d).reduce((s, n) => s + n, 0))} note={`${num(d.materials_7d.READY ?? 0)} sẵn sàng đăng`} to="/kho-video" />
            <Figure icon={<HardDrive size={17} aria-hidden />} label="Ổ đĩa còn trống" value={`${num(Math.round(d.disk.free_gb))} GB`} note={`Đã dùng ${Math.round(d.disk.pct)}% của ${num(Math.round(d.disk.total_gb))} GB`} />
          </div>

          <Card>
            <CardHead title="Từng kênh đăng" hint="Kênh nào sắp hết bài thì bổ sung nguồn hoặc xử lý thêm video trong kho." />
            <Channels rows={d.channels} />
          </Card>

          {d.failed_jobs.latest.length > 0 ? (
            <Card>
              <CardHead
                title={`Bài đăng lỗi cần anh xem (${num(d.failed_jobs.count)})`}
                action={
                  <Link to="/lich-dang?loc=FAILED" className="inline-flex min-h-9 items-center gap-1.5 rounded-xl px-3 text-[14px] font-bold text-water hover:bg-water-soft">
                    Xem tất cả <ArrowRight size={16} aria-hidden />
                  </Link>
                }
              />
              <ul>
                {d.failed_jobs.latest.map((job) => (
                  <li key={job.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-t border-line px-5 py-3 first:border-t-0">
                    <span className="font-extrabold">{job.channel || "Chưa rõ kênh"}</span>
                    <span className="text-[13.5px] text-muted">bài #{job.id} · {ago(job.finished_at)}</span>
                    <p className="w-full text-[14.5px] text-danger wrap-anywhere">{jobError(job.error || "Không ghi lý do.")}</p>
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}
        </>
      )}
    </Page>
  );
}
