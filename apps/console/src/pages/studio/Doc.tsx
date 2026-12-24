import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Film, Search, Upload as UploadIcon } from "lucide-react";
import { cn } from "@/lib/cn";
import { mmss, studioForm, studioGet, studioSend, studioUrl, useJobs } from "@/lib/studio";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Field } from "@/ui/Field";
import { Pick } from "@/ui/Pick";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tick } from "@/ui/Tick";
import { say } from "@/ui/toast";
import { Fold, JobsPanel } from "./parts";
import { FilePick } from "./Upload";

type Candidate = { provider: string; image_url: string; thumb_url: string; title: string; author: string; license: string };
type Shot = {
  shot_id: string; start_ms: number; end_ms: number; narration: string; keywords: string[]; candidates: Candidate[]; search_note: string;
  selected: null | { license: string; rights_status: string; provider: string; author: string };
};
type Segment = { start_ms: number; end_ms: number; raw_text: string; reviewed_text: string };
type Detail = {
  project: { id: number; status: string; has_video: boolean; editable: boolean; error: string | null };
  audio: { title: string | null; duration: number | null };
  doc: { duration_ms: number; language: string | null; transcript: Segment[]; beats: unknown[]; shots: Shot[] };
  rights_gate: { ok: boolean; blockers: string[]; window_end_ms: number };
};
type Config = { default_language: string; preview_sec: number; canvas: string; sources: string[]; languages: { code: string; label: string }[] };

const PROVIDER: Record<string, string> = { wikimedia: "Wikimedia", openverse: "Openverse", pexels: "Pexels", pixabay: "Pixabay", google: "Google", upload: "Ảnh của anh" };
const RIGHTS: Record<string, string> = { RIGHTS_UNKNOWN: "Chưa rõ quyền", RIGHTS_VERIFIED: "Đã kiểm quyền", APPROVED: "Được dùng", RIGHTS_RESTRICTED: "Hạn chế dùng" };
const at = (ms: number) => mmss(Math.floor(ms / 1000));
const source = (p: string) => PROVIDER[p] ?? p;

function Transcript({ d, onSaved }: { d: Detail; onSaved: (d: Detail) => void }) {
  const [draft, setDraft] = useState<Record<number, string>>({});
  const save = useMutation({
    mutationFn: () => studioSend<Detail>(`/doc/projects/${d.project.id}/transcript`, "PUT", { segments: d.doc.transcript.map((s, i) => ({ start_ms: s.start_ms, end_ms: s.end_ms, raw_text: s.raw_text, reviewed_text: draft[i] ?? s.reviewed_text })) }),
    onSuccess: (r) => { setDraft({}); onSaved(r); say.ok("Đã lưu lời đã sửa. Phụ đề dùng bản này."); },
    onError: say.fail,
  });
  const lines = d.doc.transcript;
  return (
    <Card>
      <CardHead title={`2. Lời đã chép (${lines.length} câu)`} hint={`Audio dài ${at(d.doc.duration_ms)}${d.doc.language ? `, ngôn ngữ ${d.doc.language}` : ""}. Máy chép sai chỗ nào thì sửa chỗ đó.`} action={<Button size="sm" tone="soft" busy={save.isPending} disabled={!Object.keys(draft).length} onClick={() => save.mutate()}>Lưu lời đã sửa</Button>} />
      {lines.length === 0 ? <Empty title="Không chép được lời">Audio không có tiếng nói, cảnh được chia đều theo thời gian.</Empty> : (
        <ol className="max-h-80 space-y-1.5 overflow-y-auto p-5">
          {lines.map((s, i) => (
            <li key={`${s.start_ms}-${i}`} className="flex items-center gap-2">
              <span className="tnum w-12 shrink-0 text-[13px] text-muted">{at(s.start_ms)}</span>
              <Field label={`Câu ${i + 1}`} hideLabel title={`Máy chép: ${s.raw_text}`} value={draft[i] ?? s.reviewed_text} onChange={(e) => setDraft({ ...draft, [i]: e.target.value })} wrapClass="flex-1" />
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

function ShotEditor({ id, shot, onSaved }: { id: number; shot: Shot; onSaved: (d: Detail) => void }) {
  const [query, setQuery] = useState(shot.keywords[0] ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [own, setOwn] = useState({ rights_status: "RIGHTS_UNKNOWN", license: "", credit: "", source_page: "", illustration: false });
  const base = `/doc/projects/${id}/shots/${encodeURIComponent(shot.shot_id)}`;
  const run = useMutation({ mutationFn: (job: { call: () => Promise<Detail>; done: string }) => job.call().then((r) => ({ r, done: job.done })), onSuccess: ({ r, done }) => { onSaved(r); say.ok(done); }, onError: say.fail });
  const search = () => { const typed = query.trim(); const rest = shot.keywords.filter((k) => k !== typed); run.mutate({ call: () => studioSend<Detail>(`${base}/search`, "POST", { keywords: typed ? [typed, ...rest] : rest }), done: "Đã tìm ảnh." }); };
  const attach = (f: File) => {
    const form = new FormData();
    form.append("file", f);
    for (const [k, v] of Object.entries(own)) form.append(k, String(v));
    form.append("proof_note", own.illustration ? "ảnh minh họa tự làm" : "");
    run.mutate({ call: () => studioForm<Detail>(`${base}/image`, form).then((r) => { setFile(null); return r; }), done: "Đã gắn ảnh của anh vào cảnh." });
  };
  return (
    <div className="min-w-0 space-y-4 p-5">
      <div>
        <p className="tnum text-[13.5px] text-muted">{at(shot.start_ms)} đến {at(shot.end_ms)}</p>
        <p className="mt-1 text-[15px] wrap-anywhere">{shot.narration || "Cảnh này không có lời."}</p>
        {shot.selected ? <p className="mt-2 text-[13.5px] text-leaf-deep">Đang dùng ảnh từ {source(shot.selected.provider)}: {[RIGHTS[shot.selected.rights_status] ?? shot.selected.rights_status, shot.selected.license, shot.selected.author].filter(Boolean).join(" · ")}</p> : null}
      </div>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); search(); }}>
        <Field label="Từ khoá tìm ảnh" value={query} onChange={(e) => setQuery(e.target.value)} wrapClass="w-full flex-1 sm:min-w-60" />
        <Button type="submit" tone="soft" busy={run.isPending}><Search size={16} aria-hidden /> Tìm ảnh</Button>
      </form>
      {shot.keywords.length > 1 ? <div className="flex flex-wrap gap-1.5">{shot.keywords.map((k) => <button key={k} type="button" onClick={() => setQuery(k)} className="min-h-9 rounded-full bg-soft px-3 text-[13px] font-semibold text-navy-2 hover:bg-leaf-soft">{k}</button>)}</div> : null}
      {shot.search_note ? <p className="text-[13.5px] text-warn">{shot.search_note}</p> : null}
      {shot.candidates.length ? (
        <ul className="grid grid-cols-2 gap-3 md:grid-cols-3">
          {shot.candidates.map((c, i) => (
            <li key={c.image_url} className="min-w-0">
              <button type="button" disabled={run.isPending} onClick={() => run.mutate({ call: () => studioSend<Detail>(`${base}/pick`, "POST", { index: i }), done: "Đã gắn ảnh vào cảnh." })} className="w-full overflow-hidden rounded-xl border border-line text-left hover:border-leaf disabled:opacity-55">
                <img src={c.thumb_url || c.image_url} alt={c.title || "Ảnh gợi ý"} loading="lazy" referrerPolicy="no-referrer" className="aspect-video w-full bg-soft object-cover" />
                <span className="block truncate px-2.5 py-1.5 text-[12.5px] text-muted">{source(c.provider)} · {c.license === "unknown" ? "chưa rõ quyền" : c.license}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : <p className="text-[13.5px] text-muted">Chưa có ảnh gợi ý. Bấm «Tìm ảnh».</p>}
      <Fold title="Dùng ảnh của anh cho cảnh này">
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <Pick label="Quyền dùng ảnh" value={own.rights_status} onChange={(v) => setOwn({ ...own, rights_status: v })} options={Object.entries(RIGHTS).map(([value, label]) => ({ value, label }))} />
            <Field label="Giấy phép" value={own.license} onChange={(e) => setOwn({ ...own, license: e.target.value })} />
            <Field label="Tác giả" value={own.credit} onChange={(e) => setOwn({ ...own, credit: e.target.value })} />
            <Field label="Trang nguồn" value={own.source_page} onChange={(e) => setOwn({ ...own, source_page: e.target.value })} />
          </div>
          <Tick checked={own.illustration} onChange={(v) => setOwn({ ...own, illustration: v })}>Ảnh minh hoạ tự làm</Tick>
          <div className="flex flex-wrap gap-3"><FilePick accept="image/jpeg,image/png,image/webp" label="Chọn ảnh…" file={file} onFile={setFile} /><Button disabled={!file} busy={run.isPending} onClick={() => file && attach(file)}>Gắn vào cảnh</Button></div>
        </div>
      </Fold>
    </div>
  );
}

function DocProject({ id }: { id: number }) {
  const qc = useQueryClient();
  const key = ["dung", "phim", id];
  const q = useQuery({ queryKey: key, queryFn: () => studioGet<Detail>(`/doc/projects/${id}`), refetchInterval: 4_000 });
  const [shotId, setShotId] = useState("");
  const build = useMutation({ mutationFn: (strict: boolean) => studioSend(`/doc/projects/${id}/preview`, "POST", { require_rights: strict }), onSuccess: (_r, strict) => { say.ok(strict ? "Đã xếp dựng bản chính." : "Đã xếp dựng bản xem thử."); void qc.invalidateQueries({ queryKey: ["dung"] }); }, onError: say.fail });
  if (q.isPending) return <Card><Loading rows={6} /></Card>;
  if (q.isError) return <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>;
  const d = q.data;
  const saved = (r: Detail) => qc.setQueryData(key, r);
  const shots = d.doc.shots;
  const shot = shots.find((s) => s.shot_id === shotId) ?? shots[0];
  const gate = d.rights_gate;
  return (<>
    <Transcript d={d} onSaved={saved} />
    <Card>
      <CardHead title={`3. Ảnh cho từng cảnh (${shots.filter((s) => s.selected).length}/${shots.length} cảnh có ảnh)`} hint="Chọn một cảnh rồi tìm ảnh hoặc đưa ảnh của anh lên." />
      {shots.length === 0 ? <Empty title="Chưa chia được cảnh nào" /> : (
        <div className="grid md:grid-cols-[16rem_minmax(0,1fr)]">
          <ul className="max-h-60 overflow-y-auto border-b border-line md:max-h-[36rem] md:border-b-0 md:border-r">
            {shots.map((s) => (
              <li key={s.shot_id} className="border-t border-line first:border-t-0">
                <button type="button" aria-pressed={s === shot} onClick={() => setShotId(s.shot_id)} className={cn("w-full px-5 py-2.5 text-left hover:bg-soft", s === shot && "bg-leaf-soft")}>
                  <span className="flex items-center justify-between gap-2"><span className="tnum text-[13.5px] font-bold">{at(s.start_ms)} - {at(s.end_ms)}</span><Badge tone={s.selected ? "leaf" : "warn"}>{s.selected ? "Có ảnh" : "Chưa có ảnh"}</Badge></span>
                  <span className="mt-0.5 block truncate text-[13px] text-muted">{s.narration || "Không có lời"}</span>
                </button>
              </li>
            ))}
          </ul>
          {shot ? <ShotEditor key={shot.shot_id} id={id} shot={shot} onSaved={saved} /> : null}
        </div>
      )}
    </Card>
    <Card>
      <CardHead title={`4. Dựng video (${at(gate.window_end_ms)})`} hint="Bản chính chỉ dựng được khi mọi cảnh đã rõ quyền dùng ảnh. Bản xem thử bỏ qua bước đó, không dùng để đăng." />
      <div className="space-y-4 p-5">
        <p className={cn("rounded-xl px-4 py-3 text-[14.5px] wrap-anywhere", gate.ok ? "bg-leaf-soft text-leaf-deep" : "bg-warn-soft text-warn")}>{gate.ok ? "Mọi cảnh đã đủ quyền, dựng được bản chính." : `Chưa dựng được bản chính: ${gate.blockers.slice(0, 5).join(" · ")}${gate.blockers.length > 5 ? ` và ${gate.blockers.length - 5} chỗ khác` : ""}`}</p>
        <div className="flex flex-wrap gap-2">
          <Button busy={build.isPending} onClick={() => build.mutate(true)}><Film size={16} aria-hidden /> Dựng bản chính</Button>
          <Button tone="ghost" busy={build.isPending} onClick={() => build.mutate(false)}>Dựng bản xem thử</Button>
        </div>
        {d.project.error ? <p className="text-[14.5px] font-semibold text-danger wrap-anywhere" role="alert">{d.project.error}</p> : null}
        {d.project.has_video ? <video controls preload="metadata" src={studioUrl.video(id)} className="max-h-96 w-full rounded-2xl bg-navy" /> : <p className="text-[14px] text-muted">Chưa có video. Dựng xong video hiện ở đây.</p>}
      </div>
    </Card>
  </>);
}

export function StudioDoc() {
  const f = useFilters();
  const cfg = useQuery({ queryKey: ["dung", "phim-cau-hinh"], queryFn: () => studioGet<Config>("/doc/config"), staleTime: 30_000 });
  const [file, setFile] = useState<File | null>(null);
  const [language, setLanguage] = useState("");
  const task = Number(f.get("viec")) || 0;
  const project = Number(f.get("du-an")) || 0;
  const jobs = useJobs(task ? [task] : []);
  const found = jobs.data?.jobs.find((j) => j.id === task)?.project_id ?? 0;
  const setRef = useRef(f.set);
  setRef.current = f.set;
  useEffect(() => { if (found && found !== project) setRef.current({ "du-an": found }); }, [found, project]);
  const lang = language || cfg.data?.default_language || "auto";
  const upload = useMutation({
    mutationFn: (x: File) => { const form = new FormData(); form.append("file", x); form.append("language", lang); return studioForm<{ task_id: number }>("/doc/upload", form); },
    onSuccess: (r) => { setFile(null); f.set({ viec: r.task_id, "du-an": "" }); say.ok("Đã nhận audio, đang chép lời và chia cảnh."); },
    onError: say.fail,
  });
  const c = cfg.data;
  return (
    <Page title="Phim tài liệu từ audio" about="Đưa file tiếng lên: tool chép lời, chia cảnh theo lời, anh gắn ảnh cho từng cảnh rồi dựng thành video.">
      <Card>
        <CardHead title="1. Đưa audio lên" hint={c ? `Khung ${c.canvas}, dựng ${c.preview_sec ? `${c.preview_sec} giây đầu` : "toàn bộ audio"}. Nguồn ảnh: ${c.sources.length ? c.sources.map(source).join(", ") : "chưa bật nguồn nào"}.` : undefined} />
        <div className="flex flex-wrap items-end gap-3 p-5">
          <FilePick accept="audio/*,.mp3,.wav,.m4a" label="Chọn file MP3, WAV, M4A…" file={file} onFile={setFile} />
          <Pick label="Ngôn ngữ trong audio" className="w-full sm:w-56" value={lang} onChange={setLanguage} options={(c?.languages ?? [{ code: "auto", label: "Tự nhận" }]).map((l) => ({ value: l.code, label: l.label }))} />
          <Button busy={upload.isPending} disabled={!file} onClick={() => file && upload.mutate(file)}><UploadIcon size={16} aria-hidden /> Bắt đầu</Button>
        </div>
      </Card>
      {task ? <JobsPanel ids={[task]} title="Tiến trình" /> : null}
      {project ? <DocProject key={project} id={project} /> : null}
    </Page>
  );
}
