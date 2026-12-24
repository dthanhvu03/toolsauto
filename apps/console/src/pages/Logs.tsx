import { useCallback } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { get } from "@/lib/api";
import { ago, num, when } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge, type Tone } from "@/ui/Badge";
import { Card } from "@/ui/Card";
import { Pager } from "@/ui/Pager";
import { Pick } from "@/ui/Pick";
import { SearchBox } from "@/ui/SearchBox";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";

const LEVEL: Record<string, { text: string; tone: Tone }> = {
  ERROR: { text: "Lỗi", tone: "danger" },
  CRITICAL: { text: "Lỗi nặng", tone: "danger" },
  WARNING: { text: "Cảnh báo", tone: "warn" },
  INFO: { text: "Bình thường", tone: "quiet" },
};

type Line = { level: string; text: string; count: number; detail: string };
type ProcessLog = { apps: { name: string; label: string }[]; name: string; updated_at: number | null; total: number; items: Line[] };

const KINDS = [
  { value: "", label: "Lỗi & cảnh báo" },
  { value: "chinh", label: "Mọi dòng" },
  { value: "phu", label: "File lỗi riêng" },
];
const KIND_API: Record<string, string> = { chinh: "out", phu: "error" };
/** «toolsauto.features.buffer.manager: …» → nơi ghi + nội dung. */
const SOURCE_PREFIX = /^((?:toolsauto|app)(?:\.\w+)+|maintenance|threads_growth):\s*/;

/** Log từng tiến trình, đọc từ file của PM2. Dòng lặp đã được máy chủ gộp. */
function ProcessLogs() {
  const f = useFilters();
  const kind = f.get("loai");
  const text = f.get("tim");
  const name = f.get("tien-trinh") || "Maintenance";
  const q = useQuery({
    queryKey: ["process-log", name, kind, text],
    queryFn: () => get<ProcessLog>(`/api/admin/process-log?${new URLSearchParams({ name, view: KIND_API[kind] ?? "problems", q: text, limit: "40" })}`),
    placeholderData: keepPreviousData,
    refetchInterval: 15_000,
  });
  const onSearch = useCallback((v: string) => f.set({ tim: v }), [f.set]);
  const apps = q.data?.apps ?? [{ name, label: name }];
  return (
    <Card>
      <div className="grid gap-3 border-b border-line px-5 py-4 sm:grid-cols-[minmax(0,16rem)_auto_minmax(0,1fr)] sm:items-end">
        <Pick label="Tiến trình" value={name} onChange={(v) => v && f.set({ "tien-trinh": v === "Maintenance" ? "" : v })} options={apps.map((a) => ({ value: a.name, label: a.label }))} />
        <Segments label="Loại dòng" items={KINDS} value={kind} onChange={(v) => f.set({ loai: v })} />
        <SearchBox label="Tìm trong log" placeholder="Tìm trong log" value={text} onSearch={onSearch} wrapClass="w-full" />
      </div>
      {q.isPending ? (
        <Loading rows={8} />
      ) : q.isError ? (
        <Failed error={q.error} retry={() => q.refetch()} />
      ) : (
        <>
          <p className="border-b border-line bg-paper px-5 py-2.5 text-[13.5px] text-muted">
            {q.data.updated_at ? `Dòng cuối ghi ${ago(q.data.updated_at)}. ` : "Tiến trình này chưa ghi file log. "}Mới nhất ở trên; log không ghi giờ từng dòng. Dòng giống nhau được gộp lại.
          </p>
          {q.data.items.length === 0 ? (
            <Empty title={text ? "Không có dòng nào khớp" : kind ? "Chưa có dòng nào" : "Không có lỗi hay cảnh báo nào"}>{text ? "Thử chữ khác hoặc chọn «Mọi dòng»." : undefined}</Empty>
          ) : (
            <ul className={q.isPlaceholderData ? "opacity-60" : undefined}>
              {q.data.items.map((e, i) => {
                const lv = LEVEL[e.level];
                const from = SOURCE_PREFIX.exec(e.text)?.[1];
                return (
                  <li key={`${i}-${e.text.slice(0, 40)}`} className="border-t border-line px-5 py-3 first:border-t-0">
                    <div className="flex flex-wrap items-center gap-2">
                      {lv ? <Badge tone={lv.tone}>{lv.text}</Badge> : null}
                      {e.count > 1 ? <Badge tone="water">{num(e.count)} lần</Badge> : null}
                      {from ? <span className="text-[12.5px] text-muted wrap-anywhere">{from.split(".").slice(-2).join(" › ")}</span> : null}
                    </div>
                    <p className={`text-[14.5px] wrap-anywhere ${lv || e.count > 1 || from ? "mt-1" : ""}`}>{e.text.replace(SOURCE_PREFIX, "")}</p>
                    {e.detail ? (
                      <details className="mt-1">
                        <summary className="flex min-h-10 cursor-pointer items-center text-[13.5px] font-bold text-water">Xem chi tiết kỹ thuật</summary>
                        <pre className="max-h-80 overflow-auto rounded-xl bg-paper p-3 text-[12.5px] leading-relaxed">{e.detail}</pre>
                      </details>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
          {q.data.total > q.data.items.length ? <p className="border-t border-line px-5 py-3 text-[13.5px] text-muted">Đang hiện {num(q.data.items.length)} trên {num(q.data.total)} dòng gần nhất. Gõ ô tìm để lọc bớt.</p> : null}
        </>
      )}
    </Card>
  );
}

type Event = { timestamp: string; ts_unix?: number | null; source: string; level: string; job_id?: number | null; message: string };
type Data = { events: Event[]; total: number; page: number };

/** Nhật ký đổi cài đặt ghi bằng tiếng máy («UPSERT on key X»): đọc thành câu. */
const SETTING = /^(UPSERT|UPDATE|INSERT|DELETE|RESET) on key (.+)$/i;
function sentence(m: string) {
  const hit = SETTING.exec(m.trim());
  if (hit) return `${/^(delete|reset)$/i.test(hit[1]) ? "Đưa về mặc định" : "Đổi cài đặt"} «${hit[2]}»`;
  return m.startsWith("Compliance violation") ? "Bài đăng có từ cấm" : m;
}
const CHANGES = [
  { value: "", label: "Tất cả" },
  { value: "runtime_settings_audit", label: "Đổi cài đặt" },
  { value: "violation_log", label: "Từ cấm" },
];
const SOURCE: Record<string, string> = { runtime_settings_audit: "màn Cài đặt", violation_log: "bộ soi từ cấm" };

/** Ai đổi cài đặt gì, bài nào dính từ cấm: đọc từ cơ sở dữ liệu. */
function Changes() {
  const f = useFilters();
  const source = f.get("nguon");
  const text = f.get("tim");
  const q = useQuery({
    queryKey: ["logs", source, text, f.page],
    queryFn: () => get<Data>(`/api/admin/logs?${new URLSearchParams({ source, q: text, page: String(f.page) })}`),
    placeholderData: keepPreviousData,
  });
  const onSearch = useCallback((v: string) => f.set({ tim: v }), [f.set]);
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
        <Segments label="Lọc theo loại việc" items={CHANGES} value={source} onChange={(v) => f.set({ nguon: v })} />
        <SearchBox label="Tìm trong nhật ký" placeholder="Tìm theo nội dung" value={text} onSearch={onSearch} />
      </div>
      {q.isPending ? (
        <Loading rows={10} />
      ) : q.isError ? (
        <Failed error={q.error} retry={() => q.refetch()} />
      ) : q.data.events.length === 0 ? (
        <Empty title="Không có dòng nào khớp">Thử bỏ bộ lọc hoặc đổi chữ tìm.</Empty>
      ) : (
        <>
          <ul className={q.isPlaceholderData ? "opacity-60" : undefined}>
            {q.data.events.map((e, i) => (
              <li key={`${e.timestamp}-${i}`} className="grid gap-x-4 gap-y-0.5 border-t border-line px-5 py-3 first:border-t-0 md:grid-cols-[150px_minmax(0,1fr)]">
                <span className="tnum text-[13.5px] font-bold text-muted">{e.ts_unix ? when(e.ts_unix) : e.timestamp}</span>
                <div className="min-w-0">
                  <p className="text-[14.5px] wrap-anywhere">{sentence(e.message)}</p>
                  <p className="mt-0.5 text-[13px] text-muted">
                    {SOURCE[e.source] ?? e.source}
                    {e.job_id ? ` · bài #${e.job_id}` : ""}
                  </p>
                </div>
              </li>
            ))}
          </ul>
          <Pager total={q.data.total} pageSize={30} page={f.page} onPage={(p) => f.set({ trang: p })} unit="dòng" />
        </>
      )}
    </Card>
  );
}

const VIEWS = [{ value: "", label: "Lỗi & log của tool" }, { value: "thay-doi", label: "Cài đặt & từ cấm" }];

export function Logs() {
  const f = useFilters();
  const view = f.get("xem") === "thay-doi" ? "thay-doi" : "";
  return (
    <Page title="Nhật ký" about="Lỗi từng tiến trình gặp phải, và những lần cài đặt bị đổi.">
      <Segments label="Phần đang xem" items={VIEWS} value={view} onChange={(v) => f.set({ xem: v, tim: "" })} />
      {view ? <Changes /> : <ProcessLogs />}
    </Page>
  );
}
