import { useCallback } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import { get } from "@/lib/api";
import { jobError } from "@/lib/status";
import { ago, when } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Card } from "@/ui/Card";
import { Pager } from "@/ui/Pager";
import { SearchBox } from "@/ui/SearchBox";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";

type Job = {
  id: number;
  status: string;
  channel?: string | null;
  material_id?: number | null;
  caption?: string;
  post_url?: string | null;
  schedule_ts?: number | null;
  finished_at?: number | null;
  error_message?: string;
};
type Data = { jobs: Job[]; total: number; page: number };

const TABS = [
  { value: "", label: "Chờ tới giờ" },
  { value: "DONE", label: "Đã đăng" },
  { value: "FAILED", label: "Đăng lỗi" },
];
const EMPTY: Record<string, string> = {
  "": "Không có bài nào đang chờ. Bài mới sẽ hiện ở đây khi video trong kho được xếp lịch.",
  DONE: "Chưa có bài nào đã đăng khớp bộ lọc.",
  FAILED: "Không có bài lỗi nào.",
};

export function Schedule() {
  const f = useFilters();
  const tab = f.get("loc");
  const text = f.get("tim");
  const q = useQuery({
    queryKey: ["jobs", tab, text, f.page],
    queryFn: () => get<Data>(`/api/admin/jobs?${new URLSearchParams({ status: tab === "" ? "scheduled" : tab === "DONE" ? "posted" : tab, page: String(f.page), per_page: "20", q: text, platform: "buffer" })}`),
    placeholderData: keepPreviousData,
  });
  const onSearch = useCallback((v: string) => f.set({ tim: v }), [f.set]);

  return (
    <Page title="Lịch đăng" about="Bài đang nằm trên Buffer chờ tới giờ, bài đã tới giờ đăng, và bài lỗi kèm lý do.">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
          <Segments label="Lọc theo tình trạng" items={TABS} value={tab} onChange={(v) => f.set({ loc: v })} />
          <SearchBox label="Tìm bài đăng" placeholder="Tìm theo caption hoặc mã bài" value={text} onSearch={onSearch} />
        </div>
        {q.isPending ? (
          <Loading rows={8} />
        ) : q.isError ? (
          <Failed error={q.error} retry={() => q.refetch()} />
        ) : q.data.jobs.length === 0 ? (
          <Empty title="Chưa có bài nào">{text ? "Không bài nào khớp chữ đang tìm." : EMPTY[tab]}</Empty>
        ) : (
          <>
            <ul className={q.isPlaceholderData ? "opacity-60" : undefined}>
              {q.data.jobs.map((job) => {
                const failed = job.status.toUpperCase() === "FAILED";
                return (
                  <li key={job.id} className="border-t border-line px-5 py-3.5 first:border-t-0">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="text-[15.5px] font-extrabold">{job.channel || "Chưa rõ kênh"}</span>
                      <Badge tone={failed ? "danger" : tab === "DONE" ? "leaf" : "water"}>{failed ? `Lỗi ${ago(job.finished_at)}` : `${tab === "DONE" ? "Đăng" : "Hẹn"} ${when(job.schedule_ts || job.finished_at)}`}</Badge>
                      <span className="text-[13.5px] text-muted">
                        bài #{job.id}
                        {job.material_id ? ` · video #${job.material_id}` : ""}
                      </span>
                      {job.post_url ? (
                        <a href={job.post_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[13.5px] font-bold text-water hover:underline">
                          Mở bài đăng <ExternalLink size={13} aria-hidden />
                        </a>
                      ) : null}
                    </div>
                    {job.caption ? <p className="mt-1 line-clamp-2 text-[14.5px] text-navy-2 wrap-anywhere">{job.caption}</p> : null}
                    {job.error_message ? <p className="mt-1 text-[14px] font-semibold text-danger wrap-anywhere">{jobError(job.error_message)}</p> : null}
                  </li>
                );
              })}
            </ul>
            <Pager total={q.data.total} pageSize={20} page={f.page} onPage={(p) => f.set({ trang: p })} unit="bài" />
          </>
        )}
      </Card>
    </Page>
  );
}
