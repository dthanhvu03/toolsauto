import { useState } from "react";
import { Activity, AlertCircle, AlertTriangle, ArrowDown, Bot, Check, ChevronRight, Copy, ExternalLink, Film, Layers, MessageCircle, Pause, Play, RefreshCw, Search, Server, X } from "lucide-react";
import { cn } from "@/shared/lib/cn";
import { Pagination } from "@/shared/ui/Pagination";
import { Panel } from "@/shared/ui/Panel";
import { QueryBody } from "@/shared/ui/QueryBody";
import { SearchField } from "@/shared/ui/SearchField";
import { ghostBtnClass, selectClass } from "@/shared/ui/controls";
import { LOG_PROCESSES, type ProcessLogEntry } from "../api/logsApi";
import { LOG_GROUPS, useActivityLogsController, useLogsController, useLogsView } from "../hooks/useLogsController";

const focusClass = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2";
const groupIcons = { threads: MessageCircle, video: Film, maintenance: Server, ai: Bot, all: Layers };
const levels = {
  INFO: { label: "Thông tin", style: "bg-slate-100 text-slate-600" },
  WARNING: { label: "Cảnh báo", style: "bg-amber-100 text-amber-900" },
  ERROR: { label: "Lỗi", style: "bg-red-100 text-red-800" },
  DEBUG: { label: "Kỹ thuật", style: "bg-violet-50 text-violet-700" },
  UNKNOWN: { label: "Nhật ký", style: "bg-slate-100 text-slate-600" },
};

function ActivityRow({ entry, showSource }: { entry: ProcessLogEntry; showSource: boolean }) {
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  const level = levels[entry.level];
  const issue = entry.level === "ERROR" || entry.level === "WARNING";
  const copyRaw = async () => {
    try {
      await navigator.clipboard.writeText(entry.raw);
      setCopied(true);
      setCopyError(false);
    } catch {
      setCopied(false);
      setCopyError(true);
    }
  };
  return <li data-log-row className={cn("border-l-2", entry.level === "ERROR" ? "border-l-red-400" : entry.level === "WARNING" ? "border-l-amber-400" : "border-l-transparent")}>
    <details className="group open:bg-slate-50/80">
      <summary aria-label={`Xem chi tiết: ${entry.message.split("\n")[0]}`} className={cn(
        "grid min-h-12 cursor-pointer list-none grid-cols-[minmax(0,1fr)_auto] items-start gap-x-3 gap-y-2 px-3 py-3 transition-colors hover:bg-slate-50 sm:px-4 [&::-webkit-details-marker]:hidden",
        showSource ? "md:grid-cols-[6.5rem_5.5rem_9rem_minmax(0,1fr)_1rem]" : "md:grid-cols-[6.5rem_5.5rem_minmax(0,1fr)_1rem]", focusClass,
      )}>
        <time className="col-start-1 row-start-1 min-w-0 font-mono text-[11px] leading-5 text-slate-500 [overflow-wrap:anywhere] md:col-start-auto md:row-start-auto" title={entry.timeLabel ? "Thời gian ghi trong nguồn nhật ký" : "Nguồn không ghi thời gian"}>{entry.timeLabel || "—"}</time>
        <span className={cn("col-start-2 row-start-1 mr-5 w-fit rounded px-1.5 py-0.5 text-[10px] font-semibold leading-4 md:col-start-auto md:row-start-auto md:mr-0", level.style)}>{level.label}</span>
        {showSource && <span className="col-span-2 min-w-0 text-xs leading-5 text-slate-500 md:col-span-1">{LOG_PROCESSES[entry.process]}</span>}
        <p data-log-message className={cn("col-span-2 min-w-0 whitespace-pre-wrap text-[13px] leading-5 [overflow-wrap:anywhere] md:col-span-1", issue ? "font-medium text-slate-900" : "text-slate-700")}>
          {entry.message.split("\n")[0]}
        </p>
        <ChevronRight className="col-start-2 row-start-1 mt-1 size-3.5 justify-self-end text-slate-400 transition-transform group-open:rotate-90 md:col-start-auto md:row-start-auto" aria-hidden="true" />
      </summary>
      <div className="space-y-2 border-t border-slate-100 px-3 pb-4 pt-3 sm:px-4 md:pl-[8rem]">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="min-w-0 break-words text-slate-500">{LOG_PROCESSES[entry.process]} · {entry.kind === "out" ? "Hoạt động" : "Chi tiết hệ thống"}{!entry.timeLabel && " · Không có mốc giờ"}</span>
          <button type="button" onClick={() => void copyRaw()} className={cn("inline-flex min-h-9 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-600 hover:bg-slate-50", focusClass)}>
            {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}{copied ? "Đã sao chép" : "Sao chép dòng gốc"}
          </button>
        </div>
        {copyError && <p role="status" className="text-xs text-amber-800">Chưa sao chép được. Anh có thể chọn nội dung bên dưới để sao chép.</p>}
        <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-900 p-3 font-mono text-xs leading-relaxed text-slate-200 [overflow-wrap:anywhere]">{entry.raw}</pre>
      </div>
    </details>
  </li>;
}

function ActivityLogs() {
  const ctl = useActivityLogsController();
  const [rowLimit, setRowLimit] = useState(100);
  const updated = ctl.query.dataUpdatedAt ? new Intl.DateTimeFormat("vi-VN", {
    hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "Asia/Ho_Chi_Minh",
  }).format(ctl.query.dataUpdatedAt) : null;
  const showSource = ctl.group.processes.length > 1;
  const attention = ctl.warnings + ctl.errors;
  const rows = ctl.visible.slice(0, rowLimit);
  const resetRows = () => setRowLimit(100);
  const stateLabel = ctl.query.isError ? "Chưa cập nhật được" : ctl.query.isFetching ? "Đang tải…" : ctl.automatic ? "Tự cập nhật 10 giây" : "Đã tạm dừng tự cập nhật";
  const sourceIssue = ctl.failedSources.length + ctl.missingSources.length;
  return <section aria-label="Hoạt động theo bộ phận" className="mt-4 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
    <div className="grid min-w-0 lg:grid-cols-[190px_minmax(0,1fr)]">
      <aside className="min-w-0 border-b border-slate-200 bg-slate-50/70 lg:border-b-0 lg:border-r">
        <p className="hidden px-4 pb-2 pt-5 text-[10px] font-semibold uppercase tracking-[.12em] text-slate-500 lg:block">Bộ phận</p>
        <div role="group" aria-label="Chọn bộ phận" className="flex gap-1 overflow-x-auto p-2 lg:flex-col lg:overflow-visible lg:px-2 lg:pb-4">
          {LOG_GROUPS.map((group) => {
            const Icon = groupIcons[group.key];
            const selected = ctl.group.key === group.key;
            return <button key={group.key} type="button" aria-pressed={selected} onClick={() => { ctl.changeGroup(group.key); resetRows(); }}
              className={cn("flex min-h-11 shrink-0 items-center gap-2.5 whitespace-nowrap rounded-lg px-3 text-left text-xs font-medium transition-colors lg:text-[13px]", selected ? "bg-indigo-50 text-indigo-800 ring-1 ring-inset ring-indigo-100" : "text-slate-600 hover:bg-slate-100", focusClass)}>
              <Icon className={cn("size-4 shrink-0", selected ? "text-indigo-600" : "text-slate-400")} aria-hidden="true" /><span>{group.label}</span>
              {selected && <span className="ml-auto hidden size-1.5 rounded-full bg-indigo-500 lg:block" aria-hidden="true" />}
            </button>;
          })}
        </div>
        <p className="hidden px-4 py-3 text-[11px] leading-relaxed text-slate-500 lg:block">Chỉ hiển thị nhật ký của bộ phận đang chọn.</p>
      </aside>

      <div className="min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b border-slate-100 px-3 py-3 sm:px-4">
          <div className="min-w-0">
            <h2 className="text-sm font-semibold text-slate-900">{ctl.group.label}</h2>
            <p className="mt-1 hidden text-xs text-slate-500 sm:block">{ctl.group.description}</p>
          </div>
          <div className="flex items-center gap-1">
            <span className={cn("mr-1 hidden items-center gap-1.5 text-[11px] sm:inline-flex", ctl.query.isError ? "text-amber-800" : "text-slate-500")}>
              <span className={cn("size-1.5 rounded-full", ctl.query.isError ? "bg-amber-500" : ctl.automatic ? "bg-emerald-500" : "bg-slate-400")} aria-hidden="true" />{stateLabel}
            </span>
            <button type="button" onClick={ctl.toggleAutomatic} aria-label={ctl.automatic ? "Tạm dừng cập nhật" : "Tiếp tục cập nhật"} aria-pressed={!ctl.automatic} title={ctl.automatic ? "Tạm dừng tự cập nhật" : "Tiếp tục tự cập nhật"}
              className={cn("inline-flex size-11 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100 sm:size-9", focusClass)}>
              {ctl.automatic ? <Pause className="size-4" /> : <Play className="size-4" />}
            </button>
            <button type="button" onClick={() => void ctl.query.refetch()} disabled={ctl.query.isFetching} aria-label="Làm mới" title="Làm mới nhật ký"
              className={cn("inline-flex size-11 items-center justify-center rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50 disabled:opacity-40 sm:size-9", focusClass)}>
              <RefreshCw className={cn("size-4", ctl.query.isFetching && "animate-spin")} />
            </button>
          </div>
        </div>

        <div className="border-b border-slate-100 px-3 py-3 sm:px-4">
          <form onSubmit={(event) => { event.preventDefault(); ctl.applySearch(); resetRows(); }} className="flex min-w-0 items-center gap-2">
            <div className="relative min-w-0 flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" aria-hidden="true" />
              <input aria-label="Tìm trong các dòng đã tải…" placeholder="Tìm trong các dòng đã tải…" value={ctl.qDraft} onChange={(event) => ctl.setQDraft(event.target.value)}
                className={cn("h-11 w-full min-w-0 rounded-lg border border-slate-200 bg-slate-50/60 pl-9 pr-9 text-base placeholder:text-slate-400 sm:h-9 sm:text-sm", focusClass)} />
              {ctl.qDraft && <button type="button" aria-label="Xóa tìm kiếm" onClick={() => { ctl.clearSearch(); resetRows(); }} className={cn("absolute right-0 top-0 flex size-11 items-center justify-center rounded-lg text-slate-400 hover:text-slate-700 sm:size-9", focusClass)}><X className="size-3.5" /></button>}
            </div>
            <button type="submit" className={cn("min-h-11 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50 sm:min-h-9", focusClass)}>Tìm</button>
          </form>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
            <div role="group" aria-label="Loại hoạt động" className="flex min-w-0 gap-1">
              {([
                ["activity", "Hoạt động", "Hoạt động", ctl.entries.filter((entry) => !entry.technical).length],
                ["attention", "Cần chú ý", "Cần chú ý", attention],
                ["all", "Mọi dòng", "Cả chi tiết kỹ thuật", ctl.entries.length],
              ] as const).map(([mode, label, accessible, count]) => <button key={mode} type="button" aria-label={accessible} aria-pressed={ctl.mode === mode} onClick={() => { ctl.setMode(mode); resetRows(); }}
                className={cn("inline-flex min-h-11 items-center gap-1.5 rounded-md px-2 text-xs font-medium sm:min-h-8", ctl.mode === mode ? "bg-slate-900 text-white" : "text-slate-500 hover:bg-slate-100", focusClass)}>
                {label}<span className={cn("rounded px-1 text-[10px] tabular-nums", ctl.mode === mode ? "bg-white/15 text-white" : "bg-slate-100 text-slate-500")}>{count}</span>
              </button>)}
            </div>
            <span className="text-[11px] text-slate-500" title="Số cảnh báo và lỗi trong các dòng đã tải">{ctl.warnings} cảnh báo · {ctl.errors} lỗi</span>
          </div>
        </div>

        {ctl.query.isError && <div role="alert" className="flex items-start gap-2 border-b border-amber-200 bg-amber-50 px-4 py-3 text-xs leading-relaxed text-amber-900">
          <AlertCircle className="mt-0.5 size-4 shrink-0" /><p>Chưa cập nhật được nhật ký. {ctl.query.data ? "Dữ liệu lần tải trước vẫn được giữ bên dưới." : "Anh bấm Làm mới để thử lại."}</p>
        </div>}
        {ctl.failedSources.length > 0 && <div role="alert" className="border-b border-amber-200 bg-amber-50 px-4 py-3 text-xs leading-relaxed text-amber-900">
          <p className="flex items-center gap-2 font-medium"><AlertTriangle className="size-4 shrink-0" />Một số nguồn chưa đọc được; các nguồn còn lại vẫn hiển thị.</p>
          <ul className="mt-1 pl-6">{ctl.failedSources.map((source) => <li key={`${source.process}:${source.kind}`}>{LOG_PROCESSES[source.process]} · {source.kind === "out" ? "hoạt động" : "chi tiết hệ thống"}: {source.detail}</li>)}</ul>
        </div>}
        {ctl.missingSources.length > 0 && <p className="border-b border-slate-100 px-4 py-2 text-xs text-slate-500">{ctl.missingSources.length} nguồn chưa có tệp nhật ký. Điều này chưa cho biết tiến trình đang bật hay tắt.</p>}

        <div className={cn("hidden items-center gap-3 border-b border-slate-200 bg-slate-50/80 px-4 py-2 text-[10px] font-medium uppercase tracking-wide text-slate-500 md:grid", showSource ? "grid-cols-[6.5rem_5.5rem_9rem_minmax(0,1fr)_1rem]" : "grid-cols-[6.5rem_5.5rem_minmax(0,1fr)_1rem]")} aria-hidden="true">
          <span>Thời gian</span><span>Mức độ</span>{showSource && <span>Nguồn</span>}<span>Nội dung</span><span />
        </div>
        {ctl.query.isLoading ? <div role="status" className="space-y-3 px-4 py-10"><p className="text-sm text-slate-500">Đang tải nhật ký {ctl.group.label}…</p>{[0, 1, 2].map((i) => <div key={i} className="h-4 rounded bg-slate-100 motion-safe:animate-pulse" style={{ width: `${90 - i * 15}%` }} />)}</div>
          : rows.length ? <ul aria-label={`Nhật ký ${ctl.group.label}`} className="divide-y divide-slate-100">{rows.map((entry) => <ActivityRow key={entry.id} entry={entry} showSource={showSource} />)}</ul>
            : <div className="flex min-h-64 flex-col items-center justify-center px-5 py-12 text-center">
              <div className="mb-3 flex size-10 items-center justify-center rounded-xl bg-slate-100 text-slate-400">{ctl.query.isError ? <AlertCircle className="size-5" /> : ctl.entries.length ? <Search className="size-5" /> : <Activity className="size-5" />}</div>
              <p className="text-sm font-medium text-slate-700">{ctl.query.isError && !ctl.entries.length ? "Chưa tải được dữ liệu nhật ký." : ctl.entries.length ? "Chưa có mục khớp bộ lọc đang chọn." : "Chưa có nhật ký để hiển thị."}</p>
              <p className="mt-1 max-w-xs text-xs leading-relaxed text-slate-500">{ctl.query.isError && !ctl.entries.length ? "Kiểm tra kết nối hoặc thử làm mới lại." : ctl.entries.length ? "Thử từ khóa khác hoặc bỏ bộ lọc hiện tại." : "Nhật ký trống không đồng nghĩa bot đã dừng."}</p>
              {ctl.entries.length > 0 && <button type="button" onClick={() => { ctl.clearFilters(); resetRows(); }} className={cn(ghostBtnClass, "mt-4")}>Bỏ lọc</button>}
            </div>}
        {ctl.visible.length > rowLimit && <div className="border-t border-slate-100 py-3 text-center"><button type="button" onClick={() => setRowLimit((value) => value + 100)} className={cn("inline-flex min-h-11 items-center gap-2 rounded-lg px-4 text-xs font-medium text-indigo-700 hover:bg-indigo-50 sm:min-h-9", focusClass)}><ArrowDown className="size-3.5" />Xem thêm {Math.min(100, ctl.visible.length - rowLimit)} mục</button></div>}

        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 border-t border-slate-200 bg-slate-50/70 px-4 py-3 text-[11px] text-slate-500">
          <span aria-live="polite">{ctl.query.isLoading ? "Đang tải…" : ctl.query.isError ? "Lần cập nhật mới chưa thành công" : `${rows.length}/${ctl.visible.length} mục`}{updated && ` · Lấy dữ liệu ${updated} (VN)`}</span>
          <details className="group relative">
            <summary className={cn("flex min-h-9 cursor-pointer list-none items-center gap-1.5 rounded-md px-1 [&::-webkit-details-marker]:hidden", sourceIssue ? "text-amber-800" : "text-slate-500", focusClass)} aria-label="Xem nguồn nhật ký"><Server className="size-3.5" />{ctl.readSources}/{ctl.sources.length || "—"} nguồn<ChevronRight className="size-3 transition-transform group-open:rotate-90" /></summary>
            <ul className="mt-2 space-y-2 border-t border-slate-200 pt-2">{ctl.sources.map((source) => <li key={`${source.process}:${source.kind}`} className="flex flex-wrap gap-x-2"><span>{LOG_PROCESSES[source.process]} · {source.kind === "out" ? "hoạt động" : "chi tiết"}</span><span className={source.status === "error" || source.status === "missing" ? "text-amber-800" : "text-slate-600"}>{({ ok: "Đã đọc", empty: "Chưa có dòng", missing: "Chưa có tệp", error: "Chưa đọc được" })[source.status]}</span></li>)}</ul>
          </details>
        </div>
      </div>
    </div>
    <p className="border-t border-slate-200 bg-slate-50/60 px-4 py-2.5 text-[11px] leading-relaxed text-slate-500">Tối đa 200 dòng gần nhất mỗi nguồn. Dấu —: nguồn không ghi thời gian. Các nguồn thiếu mốc giờ được xếp riêng theo tệp.</p>
  </section>;
}

export function LogsPage() {
  const ctl = useLogsView();
  return <div className="mx-auto max-w-7xl">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="flex items-center gap-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-500"><Activity className="size-5" aria-hidden="true" /></span>
        <div><h1 className="text-xl font-semibold tracking-tight text-slate-900">Nhật ký</h1><p className="mt-0.5 text-xs leading-relaxed text-slate-500">Theo dõi hoạt động và tra cứu sự cố theo bộ phận.</p></div>
      </div>
      <a href="/app/logs" className={cn("hidden min-h-9 items-center gap-1.5 rounded-lg px-2 text-xs text-slate-500 hover:bg-white hover:text-slate-800 sm:inline-flex", focusClass)}>Giao diện cũ<ExternalLink className="size-3" /></a>
    </div>
    <div role="group" aria-label="Chế độ nhật ký" className="mt-4 flex gap-5 border-b border-slate-200">
      {([ ["activity", "Hoạt động", "Hoạt động theo bộ phận"], ["events", "Sự kiện hệ thống", "Sự kiện hệ thống"] ] as const).map(([value, label, accessible]) => <button key={value} type="button" aria-label={accessible} aria-pressed={ctl.view === value} onClick={() => ctl.changeView(value)} className={cn("min-h-11 border-b-2 px-0.5 text-sm font-medium", ctl.view === value ? "border-indigo-600 text-indigo-700" : "border-transparent text-slate-500 hover:text-slate-800", focusClass)}>{label}</button>)}
    </div>
    {ctl.view === "activity" ? <ActivityLogs /> : <DomainEvents />}
  </div>;
}


function fmtTs(unix?: number | null, fallback?: string) {
  if (unix) {
    try {
      return new Date(unix * 1000).toLocaleString("vi-VN", { hour12: false });
    } catch {
      return fallback || "—";
    }
  }
  return fallback || "—";
}

function DomainEvents() {
  const ctl = useLogsController();

  return (
    <div className="mx-auto max-w-6xl">
      <p className="mt-5 text-sm text-slate-500">Sự kiện job và thay đổi hệ thống{ctl.query.data ? ` · ${ctl.total} sự kiện` : ""}</p>
      <div className="mt-4 flex flex-wrap gap-2">
        <SearchField
          placeholder="Tìm nội dung sự kiện…"
          value={ctl.qDraft}
          onChange={ctl.setQDraft}
          onSubmit={ctl.applySearch}
        />
        <select
          className={selectClass}
          value={ctl.level}
          onChange={(e) => ctl.changeLevel(e.target.value)}
        >
          <option value="">Mọi mức độ</option>
          <option value="INFO">Thông tin</option>
          <option value="WARN">Cảnh báo</option>
          <option value="ERROR">Lỗi</option>
        </select>
      </div>
      <Panel className="mt-4">
        <QueryBody
          isLoading={ctl.query.isLoading}
          isError={ctl.query.isError}
          loadingText="Đang tải…"
          errorText="Lỗi tải logs"
        >
          {ctl.events.length === 0 ? (
            <p className="px-4 py-8 text-center text-sm text-slate-400">Không có sự kiện</p>
          ) : (
            <>
            <ul aria-label="Sự kiện hệ thống" className="divide-y divide-slate-100 md:hidden">
              {ctl.events.map((e, i) => <li key={`${e.ts_unix}-${e.source}-${i}`} className="space-y-2 p-4 text-sm [overflow-wrap:anywhere]">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                  <time>{fmtTs(e.ts_unix, e.timestamp)}</time>
                  <span className="rounded bg-slate-100 px-2 py-1 font-semibold text-slate-700">{e.level || "—"}</span>
                </div>
                <p className="text-xs text-slate-500">{e.source}{e.job_id != null ? ` · Job #${e.job_id}` : ""}</p>
                <p className="whitespace-pre-wrap text-slate-800">{e.message}</p>
              </li>)}
            </ul>
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full min-w-[720px] text-left text-sm">
                <thead className="border-b border-slate-100 bg-slate-50 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-3 py-2">Thời gian</th>
                    <th className="px-3 py-2">Nguồn</th>
                    <th className="px-3 py-2">Mức độ</th>
                    <th className="px-3 py-2">Job</th>
                    <th className="px-3 py-2">Nội dung</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {ctl.events.map((e, i) => (
                    <tr key={`${e.ts_unix}-${e.source}-${i}`} className="hover:bg-slate-50/80">
                      <td className="whitespace-nowrap px-3 py-2 text-xs text-slate-500">
                        {fmtTs(e.ts_unix, e.timestamp)}
                      </td>
                      <td className="px-3 py-2 text-xs">{e.source}</td>
                      <td className="px-3 py-2 text-xs">{e.level || "—"}</td>
                      <td className="px-3 py-2 text-xs tabular-nums">{e.job_id ?? "—"}</td>
                      <td className="max-w-[28rem] whitespace-pre-wrap px-3 py-2 text-xs text-slate-700 [overflow-wrap:anywhere]">
                        {e.message}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            </>
          )}
        </QueryBody>
      </Panel>
      <Pagination page={ctl.page} totalPages={ctl.totalPages} onPageChange={ctl.setPage} />
    </div>
  );
}
