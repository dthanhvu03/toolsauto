import { useCallback, useEffect, useState, type FormEvent } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Download, ExternalLink, PencilLine, Play, Plus, Trash2, Undo2 } from "lucide-react";
import { get, send, type Ok } from "@/lib/api";
import { VIDEO_FILTERS, bookedStatus, videoStatus } from "@/lib/status";
import { ago, num } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, FoldCard } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Field } from "@/ui/Field";
import { Pager } from "@/ui/Pager";
import { Pick } from "@/ui/Pick";
import { SearchBox } from "@/ui/SearchBox";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { say } from "@/ui/toast";
import { VideoSheet } from "./VideoSheet";

type Video = {
  id: number;
  url: string;
  title?: string;
  platform?: string;
  status: string;
  views?: number;
  account_name?: string;
  created_at?: number;
  job_id?: number;
  job_status?: string;
  job_schedule_ts?: number | null;
  error?: string;
  has_reup?: boolean;
  has_caption?: boolean;
  caption_error?: string;
  links?: string[];
  parent_id?: number | null;
  part_index?: number | null;
  part_total?: number | null;
};
type Data = { items: Video[]; page: number; per_page: number; total: number; status_counts?: Record<string, number> };

const KEY = "videos";

function useAct() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (run: () => Promise<Ok>) => run(),
    onSuccess: (r) => {
      (r.ok === false ? say.fail(new Error(r.message)) : say.ok(r.message || "Đã xong."));
      qc.invalidateQueries({ queryKey: [KEY] });
    },
    onError: say.fail,
  });
}

function AddLink() {
  const [url, setUrl] = useState("");
  const act = useAct();
  function submit(e: FormEvent) {
    e.preventDefault();
    const link = url.trim();
    if (link) act.mutate(() => send("/api/admin/viral/add-link", "POST", { url: link, process_now: true }), { onSuccess: () => setUrl("") });
  }
  return (
    <FoldCard title="Thêm một video lẻ" hint="Dán link video. «Thêm video» thì tool tải về và xử lý ngay. «Chỉ tải về xem» thì lấy bản gốc về máy, không vào kho.">
      <form onSubmit={submit} className="grid gap-3 p-5 sm:grid-cols-[1fr_auto_auto] sm:items-end">
        <Field label="Link video" placeholder="https://www.tiktok.com/@kenh/video/…" value={url} onChange={(e) => setUrl(e.target.value)} inputMode="url" autoComplete="off" required />
        <Button type="submit" busy={act.isPending}>
          <Plus size={18} aria-hidden /> Thêm video
        </Button>
        <Button tone="soft" disabled={act.isPending || !url.trim()} onClick={() => act.mutate(() => send("/api/admin/viral-fetch", "POST", { url: url.trim() }), { onSuccess: () => setUrl("") })}>
          <Download size={18} aria-hidden /> Chỉ tải về xem
        </Button>
      </form>
    </FoldCard>
  );
}

const isDone = (s: string) => ["READY", "DRAFTED"].includes(s);

function Row({ v, onDelete, onOpen }: { v: Video; onDelete: (v: Video) => void; onOpen: (id: number) => void }) {
  const act = useAct();
  const st = videoStatus(v.status);
  const status = v.status.toUpperCase();
  const run = (action: string) => act.mutate(() => send(`/api/admin/viral/${v.id}/${action}`, "POST"));

  return (
    <li className="grid gap-3 border-t border-line px-5 py-3.5 first:border-t-0 md:grid-cols-[minmax(0,1fr)_auto] md:items-center">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <span className="tnum text-[13.5px] font-bold text-muted">#{v.id}</span>
          <Badge tone={st.tone}>{st.text}</Badge>
          {v.job_status ? <Badge tone={bookedStatus(v.job_status, v.job_schedule_ts).tone}>Bài #{v.job_id}: {bookedStatus(v.job_status, v.job_schedule_ts).text}</Badge> : null}
          {v.links?.length ? <Badge tone="leaf">Link {v.links.join(" + ")}</Badge> : null}
        </div>
        <a href={v.url} target="_blank" rel="noreferrer" className="mt-1 flex items-center gap-1.5 text-[15px] font-semibold hover:text-leaf">
          <span className={v.title ? "line-clamp-2 wrap-anywhere" : "truncate"}>{v.title || v.url.replace(/^https?:\/\/(www\.)?/, "")}</span>
          <ExternalLink size={14} className="shrink-0 text-muted" aria-hidden />
        </a>
        <p className="mt-0.5 text-[13.5px] text-muted">
          {v.account_name && v.account_name !== "—" ? `Đăng lên ${v.account_name} · ` : ""}
          {v.views ? `${num(v.views)} lượt xem · ` : ""}
          về kho {ago(v.created_at)}
          {v.parent_id && v.part_index ? ` · phần ${v.part_index}/${v.part_total ?? "?"} của #${v.parent_id}` : ""}
        </p>
        {status === "FAILED" ? <p className="mt-1 line-clamp-2 text-[14px] font-semibold text-danger wrap-anywhere">{v.error || "Không ghi lý do."}</p> : null}
        {status === "DUPLICATE" && v.error ? <p className="mt-1 line-clamp-2 text-[13.5px] text-muted wrap-anywhere">{v.error}</p> : null}
        {isDone(status) && !v.has_caption ? <p className="mt-1 text-[13.5px] font-semibold text-warn">{v.caption_error ? "AI viết caption bị lỗi" : "Chưa có caption"}</p> : null}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button tone="soft" size="sm" onClick={() => onOpen(v.id)}>
          <PencilLine size={15} aria-hidden /> Xem & sửa
        </Button>
        {status === "REUP" || status === "NEW" || status === "FAILED" ? (
          <Button tone="soft" size="sm" busy={act.isPending} onClick={() => run("process")}>
            <Play size={15} aria-hidden /> {status === "FAILED" ? "Xử lý lại" : "Xử lý ngay"}
          </Button>
        ) : null}
        {status === "READY" ? (
          <Button tone="soft" size="sm" busy={act.isPending} onClick={() => run("posted")}>
            <Check size={15} aria-hidden /> Báo đã đăng
          </Button>
        ) : null}
        {status === "POSTED" ? (
          <Button tone="ghost" size="sm" busy={act.isPending} onClick={() => run("unposted")}>
            <Undo2 size={15} aria-hidden /> Bỏ dấu đăng
          </Button>
        ) : null}
        <Button tone="ghost" size="sm" className="ml-auto md:ml-0" onClick={() => onDelete(v)} aria-label={`Xoá video #${v.id}`}>
          <Trash2 size={16} aria-hidden />
        </Button>
      </div>
    </li>
  );
}

const PLATFORMS = [
  { value: "tat-ca", label: "Nền tảng" },
  { value: "tiktok", label: "TikTok" },
  { value: "youtube", label: "YouTube" },
  { value: "facebook", label: "Facebook" },
  { value: "instagram", label: "Instagram" },
];
const VIEWS = [
  { value: "0", label: "Lượt xem" },
  { value: "10000", label: "Từ 10 nghìn" },
  { value: "100000", label: "Từ 100 nghìn" },
  { value: "1000000", label: "Từ 1 triệu" },
];

const CAPTIONS = [
  { value: "tat-ca", label: "Có hay chưa có caption" },
  { value: "thieu", label: "Chưa có caption" },
];

export function Videos() {
  const f = useFilters();
  const status = f.get("loc");
  const text = f.get("tim");
  const platform = f.get("nen-tang");
  const views = f.get("luot-xem");
  const noCaption = f.get("caption") === "thieu";
  const linked = Number(f.get("xem")) || 0;
  const q = useQuery({
    queryKey: [KEY, "list", status, text, platform, views, noCaption, f.page],
    queryFn: () => get<Data>(`/api/admin/viral?${new URLSearchParams({ page: String(f.page), per_page: "50", status, q: text, platform, min_views: views || "0", no_caption: String(noCaption) })}`),
    // Đang có video chạy thì tự làm mới, khỏi bấm tải lại.
    refetchInterval: (s) => (s.state.data?.items.some((v) => v.status === "PROCESSING") ? 10_000 : false),
    placeholderData: keepPreviousData,
  });
  const [openId, setOpenId] = useState<number | null>(null);
  // Link từ Telegram «?xem=68»: mở đúng video đó rồi gỡ khỏi địa chỉ để đóng xong không mở lại.
  useEffect(() => { if (linked) { setOpenId(linked); f.set({ xem: "", trang: f.page }); } }, [linked, f]);
  const [doomed, setDoomed] = useState<Video | null>(null);
  const act = useAct();
  const counts = q.data?.status_counts ?? {};
  const onSearch = useCallback((v: string) => f.set({ tim: v }), [f.set]);

  return (
    <Page
      title="Kho video"
      about="Mọi video đã lấy về, đang ở bước nào trên đường lên kênh."
      action={
        (counts.NEW ?? 0) > 0 ? (
          <Button tone="navy" busy={act.isPending} onClick={() => act.mutate(() => send("/api/admin/viral/process-new", "POST", { limit: 3 }))}>
            <Play size={18} aria-hidden /> Xử lý 3 video mới
          </Button>
        ) : undefined
      }
    >
      <AddLink />
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
          <Segments
            label="Lọc theo trạng thái"
            value={status}
            onChange={(v) => f.set({ loc: v })}
            // Máy chủ chỉ đếm sẵn vài trạng thái; trạng thái nào không có số thì để trống, không ghi 0 cho sai.
            items={[{ value: "", label: "Tất cả" }, ...VIDEO_FILTERS.map((s) => ({ value: s, label: videoStatus(s).text, count: counts[s] }))]}
          />
          <SearchBox label="Tìm video" placeholder="Tìm tên, caption, link, mã" value={text} onSearch={onSearch} />
          <div className="grid w-full grid-cols-2 gap-2 sm:w-auto sm:min-w-[500px] sm:grid-cols-3">
            <Pick label="Nền tảng" hideLabel value={platform || "tat-ca"} onChange={(v) => f.set({ "nen-tang": v === "tat-ca" ? "" : v })} options={PLATFORMS} />
            <Pick label="Lượt xem ít nhất" hideLabel value={views || "0"} onChange={(v) => f.set({ "luot-xem": v === "0" ? "" : v })} options={VIEWS} />
            <Pick className="col-span-2 sm:col-span-1" label="Caption" hideLabel value={noCaption ? "thieu" : "tat-ca"} onChange={(v) => f.set({ caption: v === "thieu" ? v : "" })} options={CAPTIONS} />
          </div>
        </div>
        {q.isPending ? (
          <Loading rows={8} />
        ) : q.isError ? (
          <Failed error={q.error} retry={() => q.refetch()} />
        ) : q.data.items.length === 0 ? (
          <Empty title="Không có video nào khớp">Thử bỏ bộ lọc hoặc đổi chữ tìm.</Empty>
        ) : (
          <>
            <ul className={q.isPlaceholderData ? "opacity-60" : undefined}>
              {q.data.items.map((v) => (
                <Row key={v.id} v={v} onDelete={setDoomed} onOpen={setOpenId} />
              ))}
            </ul>
            <Pager total={q.data.total} pageSize={q.data.per_page} page={f.page} onPage={(p) => f.set({ trang: p })} unit="video" />
          </>
        )}
      </Card>

      <VideoSheet id={openId} onClose={() => setOpenId(null)} />

      <Confirm
        open={doomed !== null}
        onClose={() => setDoomed(null)}
        title={`Xoá video #${doomed?.id}?`}
        action="Xoá video"
        busy={act.isPending}
        onConfirm={() => doomed && act.mutate(() => send(`/api/admin/viral/${doomed.id}/delete`, "POST"), { onSettled: () => setDoomed(null) })}
      >
        Video bị gỡ khỏi kho và không lên lịch đăng nữa. Việc này không hoàn tác được.
      </Confirm>
    </Page>
  );
}
