import { useState } from "react";
import { Link } from "react-router-dom";
import { Film } from "lucide-react";
import { MAKING, mmss, PROJECT, studioSend, studioUrl, useDo, useProjects, useSetup, type ProjectRow, type ProjectStatus } from "@/lib/studio";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { JobsPanel, ManualPost, Tags } from "./parts";
import { UploadVideo } from "./Upload";

const COLUMNS: { value: string; label: string; statuses: ProjectStatus[] }[] = [
  { value: "dang-lam", label: "Đang làm", statuses: MAKING },
  { value: "cho-duyet", label: "Chờ duyệt", statuses: ["REVIEW"] },
  { value: "da-duyet", label: "Đã duyệt", statuses: ["APPROVED"] },
  { value: "da-hen", label: "Đã hẹn giờ", statuses: ["SCHEDULED"] },
  { value: "da-dang", label: "Đã đăng", statuses: ["POSTED"] },
  { value: "loi", label: "Lỗi, đã bỏ", statuses: ["FAILED", "REJECTED"] },
];

function ProjectCard({ p, busy, onApprove, onReject }: { p: ProjectRow; busy: boolean; onApprove: () => void; onReject: () => void }) {
  const st = PROJECT[p.status];
  const manual = p.channel_id == null;
  return (
    <li className="flex min-w-0 flex-col overflow-hidden rounded-2xl border border-line bg-card shadow-card">
      <Link to={`/du-an-dung/${p.id}`} className="relative block aspect-[9/16] max-h-72 bg-navy" aria-label={`Mở dự án #${p.id}`}>
        {p.has_video ? <img src={studioUrl.poster(p.id, p.rendered_at)} alt="" loading="lazy" className="h-full w-full object-cover" /> : <span className="grid h-full place-items-center text-mint"><Film size={30} aria-hidden /></span>}
        <span className="absolute left-2 top-2"><Badge tone={st.tone}>{st.text}</Badge></span>
        {p.duration ? <span className="tnum absolute bottom-2 right-2 rounded-md bg-navy/80 px-1.5 py-0.5 text-[12.5px] text-white">{mmss(p.duration)}</span> : null}
      </Link>
      <div className="flex flex-1 flex-col gap-2 p-3.5">
        <p className="flex items-baseline justify-between gap-2 text-[14px]"><b className="min-w-0 wrap-anywhere">{manual ? "Đăng tay" : p.channel}</b><span className="shrink-0 text-[12.5px] text-muted">#{p.id}</span></p>
        {p.parent_project_id ? <p className="text-[13px] text-water">Biến thể của #{p.parent_project_id}</p> : null}
        <Tags tags={p.tags ?? []} />
        <p className={p.status === "FAILED" ? "line-clamp-4 text-[13.5px] text-danger wrap-anywhere" : "line-clamp-3 text-[13.5px] text-muted wrap-anywhere"}>{p.status === "FAILED" ? p.error : p.caption || "Chưa có caption"}</p>
        <div className="mt-auto flex flex-wrap gap-1.5">
          {p.status === "REVIEW" ? (<>
            <Button size="sm" disabled={busy} onClick={onApprove}>{manual ? "Duyệt" : "Duyệt, gửi Buffer"}</Button>
            <Button size="sm" tone="danger" disabled={busy} onClick={onReject}>Bỏ</Button>
          </>) : null}
          {manual && p.status === "APPROVED" ? <ManualPost id={p.id} caption={p.caption} hashtags={p.hashtags ?? []} /> : null}
        </div>
      </div>
    </li>
  );
}

export function StudioBoard() {
  const f = useFilters();
  const q = useProjects();
  const setup = useSetup();
  const [drop, setDrop] = useState<ProjectRow | null>(null);
  const approve = useDo((p: ProjectRow) => studioSend(`/projects/${p.id}/approve`, "POST").then(() => p.channel_id == null), (manual) => (manual ? "Đã duyệt. Tải video ở «Đã duyệt» để đăng tay." : "Đã duyệt, đang chuyển sang Buffer."));
  const reject = useDo((id: number) => studioSend(`/projects/${id}/reject`, "POST", { reason: "" }), "Đã bỏ dự án.");
  const col = COLUMNS.find((c) => c.value === f.get("loc")) ?? COLUMNS[1];
  const count = (st: ProjectStatus[]) => st.reduce((n, s) => n + (q.data?.counts[s] ?? 0), 0);
  const items = (q.data?.projects ?? []).filter((p) => col.statuses.includes(p.status));
  return (
    <Page title="Dự án dựng" about="Video tool tự dựng: theo dõi đang dựng tới đâu, xem lại, sửa, rồi duyệt để đăng.">
      <UploadVideo channels={setup.data?.channels ?? []} />
      <JobsPanel hideDone />
      <Segments label="Lọc theo bước" value={col.value} onChange={(v) => f.set({ loc: v })} items={COLUMNS.map((c) => ({ value: c.value, label: c.label, count: q.data ? count(c.statuses) : undefined }))} />
      {q.isPending ? <Card><Loading rows={5} /></Card> : q.isError ? <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
        : items.length === 0 ? <Card><Empty title={`Không có video nào ở «${col.label}»`} /></Card>
        : <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">{items.map((p) => <ProjectCard key={p.id} p={p} busy={approve.isPending || reject.isPending} onApprove={() => approve.mutate(p)} onReject={() => setDrop(p)} />)}</ul>}
      <Confirm open={!!drop} onClose={() => setDrop(null)} title={`Bỏ dự án #${drop?.id}?`} action="Bỏ dự án" onConfirm={() => { if (drop) reject.mutate(drop.id); setDrop(null); }}>
        <p>Video này sẽ không được đăng và chuyển sang «Lỗi, đã bỏ».</p>
      </Confirm>
    </Page>
  );
}
