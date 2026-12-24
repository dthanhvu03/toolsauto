import { useCallback } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { get } from "@/lib/api";
import { when } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge, type Tone } from "@/ui/Badge";
import { Card } from "@/ui/Card";
import { Pager } from "@/ui/Pager";
import { SearchBox } from "@/ui/SearchBox";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";

type Event = { timestamp: string; ts_unix?: number | null; source: string; level: string; job_id?: number | null; message: string };
type Data = { events: Event[]; total: number; page: number };

/** Nhật ký đổi cài đặt ghi bằng tiếng máy («UPSERT on key X»): đọc thành câu. */
const SETTING = /^(UPSERT|UPDATE|INSERT|DELETE|RESET) on key (.+)$/i;
const sentence = (m: string) => { const hit = SETTING.exec(m.trim()); return hit ? `${/^(delete|reset)$/i.test(hit[1]) ? "Đưa về mặc định" : "Đổi cài đặt"} «${hit[2]}»` : m; };
const SOURCE: Record<string, string> = { runtime_settings_audit: "màn Cài đặt" };

const LEVELS = [
  { value: "", label: "Tất cả" },
  { value: "ERROR", label: "Lỗi" },
  { value: "WARNING", label: "Cảnh báo" },
  { value: "INFO", label: "Thường" },
];
const LEVEL: Record<string, { text: string; tone: Tone }> = {
  ERROR: { text: "Lỗi", tone: "danger" },
  CRITICAL: { text: "Lỗi nặng", tone: "danger" },
  WARNING: { text: "Cảnh báo", tone: "warn" },
  WARN: { text: "Cảnh báo", tone: "warn" },
  INFO: { text: "Bình thường", tone: "quiet" },
};

export function Logs() {
  const f = useFilters();
  const level = f.get("loc");
  const text = f.get("tim");
  const q = useQuery({
    queryKey: ["logs", level, text, f.page],
    queryFn: () => get<Data>(`/api/admin/logs?${new URLSearchParams({ level, q: text, page: String(f.page) })}`),
    placeholderData: keepPreviousData,
  });
  const onSearch = useCallback((v: string) => f.set({ tim: v }), [f.set]);

  return (
    <Page title="Nhật ký" about="Việc tool đã làm và lỗi gặp phải, mới nhất ở trên.">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
          <Segments label="Lọc theo mức" items={LEVELS} value={level} onChange={(v) => f.set({ loc: v })} />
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
              {q.data.events.map((e, i) => {
                const lv = LEVEL[e.level.toUpperCase()] ?? { text: e.level || "Khác", tone: "quiet" as Tone };
                return (
                  <li key={`${e.timestamp}-${i}`} className="grid gap-x-4 gap-y-1 border-t border-line px-5 py-3 first:border-t-0 md:grid-cols-[150px_minmax(0,1fr)]">
                    <div className="flex items-center gap-2 md:flex-col md:items-start md:gap-1">
                      <span className="tnum text-[13.5px] font-bold text-muted">{e.ts_unix ? when(e.ts_unix) : e.timestamp}</span>
                      <Badge tone={lv.tone}>{lv.text}</Badge>
                    </div>
                    <div className="min-w-0">
                      <p className="text-[14.5px] wrap-anywhere">{sentence(e.message)}</p>
                      <p className="mt-0.5 text-[13px] text-muted">
                        {SOURCE[e.source] ?? e.source}
                        {e.job_id ? ` · bài #${e.job_id}` : ""}
                      </p>
                    </div>
                  </li>
                );
              })}
            </ul>
            <Pager total={q.data.total} pageSize={30} page={f.page} onPage={(p) => f.set({ trang: p })} unit="dòng" />
          </>
        )}
      </Card>
    </Page>
  );
}
