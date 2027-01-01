import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Check, CircleDashed, Clock, Download, ExternalLink, LoaderCircle, Minus, Play, RotateCw, Square, TriangleAlert, X } from "lucide-react";
import { Collapsible } from "@ark-ui/react/collapsible";
import { sendForBlob } from "@/lib/api";
import { cn } from "@/lib/cn";
import { lutName, mmss, studioSend, studioUrl, useAssets, useDo, useJobs, useSetup, useVoices, voiceOptions, type Job, type JobStep, type Techniques } from "@/lib/studio";
import { Badge, type Tone } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Copy } from "@/ui/Copy";
import { Field } from "@/ui/Field";
import { Pick } from "@/ui/Pick";
import { Tick } from "@/ui/Tick";
import { say } from "@/ui/toast";

export const LINK_BUTTON = "inline-flex min-h-9 items-center justify-center gap-1.5 rounded-xl px-3 text-[13px] font-bold";

/** Các kỹ thuật đang dùng của một video (máy chủ trả sẵn chữ). */
export function Tags({ tags }: { tags: string[] }) {
  return tags.length ? <ul className="flex flex-wrap gap-1">{tags.map((t) => <li key={t} className="rounded-md bg-soft px-1.5 py-0.5 text-[12px] font-semibold text-navy-2">{t}</li>)}</ul> : null;
}

/** Video đăng tay đã duyệt: tải về, chép caption, đăng xong thì đánh dấu. */
export function ManualPost({ id, caption, hashtags }: { id: number; caption: string | null; hashtags: string[] }) {
  const posted = useDo(() => studioSend(`/projects/${id}/posted`, "POST"), "Đã đánh dấu là đã đăng.");
  const text = [caption ?? "", hashtags.join(" ")].filter(Boolean).join("\n\n");
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <a href={studioUrl.download(id)} download className={cn(LINK_BUTTON, "bg-navy text-white hover:bg-navy-2")}><Download size={14} aria-hidden /> Tải video</a>
      {text ? <Copy value={text} what="caption và hashtag" /> : null}
      <Button size="sm" tone="soft" busy={posted.isPending} onClick={() => posted.mutate()}>Đã đăng</Button>
    </div>
  );
}

const STATE: Record<Job["state"], { text: string; tone: Tone }> = {
  running: { text: "Đang chạy", tone: "water" }, queued: { text: "Đang chờ", tone: "quiet" }, retry: { text: "Sẽ thử lại", tone: "warn" }, failed: { text: "Lỗi", tone: "danger" },
  review: { text: "Chờ duyệt", tone: "leaf" }, done: { text: "Xong", tone: "leaf" }, stopped: { text: "Dừng", tone: "quiet" },
};
const STEP: Record<JobStep["status"], { icon: typeof Check; look: string; text: string }> = {
  done: { icon: Check, look: "bg-leaf-soft text-leaf-deep", text: "xong" }, running: { icon: LoaderCircle, look: "bg-water-soft font-bold text-water", text: "đang chạy" },
  queued: { icon: Clock, look: "bg-soft text-navy-2", text: "đang chờ" }, retry: { icon: RotateCw, look: "bg-warn-soft text-warn", text: "sẽ thử lại" },
  failed: { icon: X, look: "bg-danger-soft font-bold text-danger", text: "lỗi" }, warn: { icon: TriangleAlert, look: "bg-warn-soft font-bold text-warn", text: "có cảnh báo" },
  waiting: { icon: CircleDashed, look: "bg-leaf-soft text-leaf-deep", text: "chờ anh duyệt" }, pending: { icon: CircleDashed, look: "bg-paper text-muted", text: "chưa tới" },
  skipped: { icon: Minus, look: "bg-paper text-muted", text: "bỏ qua" }, cancelled: { icon: X, look: "bg-soft text-muted", text: "đã huỷ" },
};

function JobRow({ job, now }: { job: Job; now: number }) {
  const st = STATE[job.state];
  const resume = useDo(() => studioSend(`/remake/${job.id}/resume`, "POST"), "Đã xếp lại, làm tiếp từ đoạn đang dở.");
  return (
    <li className="border-t border-line px-5 py-3.5 first:border-t-0">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
        <Badge tone={st.tone}>{st.text}</Badge>
        <span className="text-[13px] text-muted">{job.source}</span>
        <b className="min-w-0 flex-1 basis-48 text-[14.5px] wrap-anywhere">{job.title}</b>
        {job.url ? <a href={job.url} target="_blank" rel="noreferrer" className="grid h-9 w-9 place-items-center rounded-lg text-water hover:bg-water-soft" aria-label="Mở link gốc"><ExternalLink size={16} aria-hidden /></a> : null}
        {job.project_id ? <Link to={`/du-an-dung/${job.project_id}`} className="text-[14px] font-bold text-water hover:underline">{job.state === "review" ? "Xem và duyệt" : "Mở"} dự án #{job.project_id}</Link> : null}
        {job.can_resume ? <Button size="sm" tone="soft" busy={resume.isPending} onClick={() => resume.mutate()}>Làm tiếp</Button> : null}
      </div>
      <ol className="mt-2 flex flex-wrap gap-1.5">
        {job.steps.map((s) => {
          const look = STEP[s.status];
          return (
            <li key={s.stage} title={s.note ?? undefined} className={cn("inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[12.5px]", look.look)}>
              <look.icon size={13} aria-hidden className={s.status === "running" ? "animate-spin" : undefined} /> {s.label}<span className="sr-only">: {look.text}</span>
              {s.status === "running" && s.started_at ? <span className="tnum">{mmss(now - s.started_at)}</span> : null}
            </li>
          );
        })}
      </ol>
      {job.summary ? <p className={cn("mt-2 text-[13.5px] wrap-anywhere", job.state === "failed" ? "font-bold text-danger" : job.state === "retry" ? "text-warn" : "text-muted")}>{job.summary}</p> : null}
    </li>
  );
}

/** Tiến trình từng video. `hideDone` ẩn việc đã xong hoặc đang chờ duyệt vì đã có thẻ dự án bên dưới. */
export function JobsPanel({ ids, title = "Đang dựng", hideDone, onHide }: { ids?: number[]; title?: string; hideDone?: boolean; onHide?: () => void }) {
  const q = useJobs(ids);
  const [all, setAll] = useState(false);
  const [, tick] = useState(0);
  const active = q.data?.active ?? 0;
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [active]);
  const list = (q.data?.jobs ?? []).filter((j) => !hideDone || (j.state !== "done" && j.state !== "review" && j.project_status !== "REJECTED"));
  if (!q.data || !list.length) return null;
  // Giờ máy chủ lúc trả lời cộng thời gian đã trôi: đồng hồ không lệch theo máy người xem.
  const now = q.data.now + (Date.now() - q.dataUpdatedAt) / 1000;
  return (
    <Card>
      <CardHead title={title} hint={active ? `${active} việc đang chạy, trang tự cập nhật.` : "Không có việc nào đang chạy."} action={onHide ? <Button size="sm" tone="ghost" onClick={onHide}>Ẩn danh sách này</Button> : null} />
      <ul>{(all ? list : list.slice(0, 6)).map((j) => <JobRow key={j.id} job={j} now={now} />)}</ul>
      {list.length > 6 ? <div className="border-t border-line px-5 py-2"><Button size="sm" tone="ghost" onClick={() => setAll(!all)}>{all ? "Thu gọn" : `Xem thêm ${list.length - 6} việc`}</Button></div> : null}
    </Card>
  );
}

/** Chọn giọng lồng tiếng của kênh và nghe thử. Để trống thì theo mẫu dựng. */
export function VoicePicker({ value, disabled, onChange }: { value: string | null; disabled?: boolean; onChange: (v: string | null) => void }) {
  const q = useVoices();
  const [phase, setPhase] = useState<"idle" | "loading" | "playing">("idle");
  const audio = useRef<HTMLAudioElement | null>(null);
  const stop = () => {
    if (audio.current) { audio.current.pause(); URL.revokeObjectURL(audio.current.src); }
    audio.current = null;
    setPhase("idle");
  };
  useEffect(() => () => { audio.current?.pause(); }, []);
  const play = async () => {
    stop();
    setPhase("loading");
    try {
      const a = new Audio(URL.createObjectURL(await sendForBlob(studioUrl.voicePreview, { voice: value })));
      audio.current = a;
      a.onended = stop;
      await a.play();
      setPhase("playing");
    } catch (e) { stop(); say.fail(e as Error); }
  };
  const options = voiceOptions(q.data?.voices ?? []);
  if (value && !options.some((o) => o.value === value)) options.unshift({ value, label: value, hint: undefined });
  const online = q.data?.online ?? false;
  return (
    <div>
      <div className="flex flex-wrap items-end gap-2">
        <Pick label="Giọng lồng tiếng" className="w-full sm:w-72" value={value ?? "-"} disabled={disabled} onChange={(v) => onChange(v === "-" ? null : v)} options={[{ value: "-", label: "Theo mẫu dựng" }, ...options]} />
        <Button tone="ghost" disabled={!value || !online || phase === "loading"} onClick={() => (phase === "playing" ? stop() : void play())}>
          {phase === "playing" ? <><Square size={15} aria-hidden /> Dừng</> : <><Play size={15} aria-hidden /> {phase === "loading" ? "Đang đọc…" : "Nghe thử"}</>}
        </Button>
      </div>
      {q.data && !online ? <p className="mt-1.5 text-[13.5px] text-warn">Máy đọc giọng VieNeu đang tắt, lồng tiếng sẽ dùng giọng dự phòng.</p> : null}
    </div>
  );
}

/** Chọn kỹ thuật dựng cho video đưa vào: phụ đề, lồng tiếng, câu mở đầu, nhạc nền, lật gương, tông màu. */
export function TechniquePicker({ value, onChange }: { value: Techniques; onChange: (t: Techniques) => void }) {
  const setup = useSetup();
  const voices = useVoices();
  const assets = useAssets("audio");
  const music = (assets.data?.assets ?? []).filter((a) => a.kind === "audio" && a.origin === "brand" && a.has_audio);
  const luts = setup.data?.luts ?? [];
  const set = (patch: Partial<Techniques>) => onChange({ ...value, ...patch });
  const touched = useRef(false);
  // Có nhạc trong kho thì chọn sẵn bài đầu, trừ khi anh đã tự bỏ.
  useEffect(() => { if (value.music_asset_id == null && music.length && !touched.current) set({ music_asset_id: music[0].id }); }, [music.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const box = "min-w-0 rounded-xl border border-line px-4 py-2.5";
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      <div className={box}>
        <Tick checked={value.subtitles} onChange={(v) => set({ subtitles: v })}>Phụ đề tiếng Việt</Tick>
        <p className="text-[13px] text-muted">Bỏ chọn nếu video gốc đã có chữ sẵn.</p>
      </div>
      <div className={box}>
        <Tick checked={value.dub} onChange={(v) => set({ dub: v })}>Lồng tiếng Việt</Tick>
        {value.dub ? <Pick label="Giọng đọc" hideLabel value={value.vieneu_voice || "-"} onChange={(v) => set({ vieneu_voice: v === "-" ? "" : v })} options={[{ value: "-", label: "Giọng của kênh" }, ...voiceOptions(voices.data?.voices ?? [])]} /> : null}
        <p className="mt-1 text-[13px] text-muted">Video đã nói tiếng Việt hoặc không có lời thì giữ tiếng gốc.</p>
      </div>
      <div className={box}>
        <Tick checked={!!value.music_asset_id} disabled={!music.length} onChange={(v) => { touched.current = true; set({ music_asset_id: v ? (music[0]?.id ?? null) : null }); }}>Nhạc nền</Tick>
        {music.length ? (value.music_asset_id ? <Pick label="Bài nhạc" hideLabel value={String(value.music_asset_id)} onChange={(v) => set({ music_asset_id: Number(v) })} options={music.map((a) => ({ value: String(a.id), label: a.title || `Nhạc #${a.id}` }))} /> : null)
          : <p className="text-[13px] text-muted">Chưa có nhạc. Tải lên ở <Link to="/nguyen-lieu" className="font-bold text-water hover:underline">Nguyên liệu dựng</Link>.</p>}
      </div>
      <div className={box}><Field label="Câu chữ mở đầu video" placeholder="Để trống là không có" value={value.hook} onChange={(e) => set({ hook: e.target.value })} /></div>
      <div className={box}>
        <Tick checked={value.mirror} onChange={(v) => set({ mirror: v })}>Lật gương</Tick>
        <p className="text-[13px] text-muted">Lật ngang toàn bộ video.</p>
      </div>
      <div className={box}>
        {luts.length ? <Pick label="Tông màu" value={value.lut || "-"} onChange={(v) => set({ lut: v === "-" ? "" : v })} options={[{ value: "-", label: "Màu gốc" }, ...luts.map((l) => ({ value: l, label: lutName(l) }))]} />
          : <p className="py-2 text-[13px] text-muted">Tông màu: chưa có file .cube trong storage/media/luts.</p>}
      </div>
    </div>
  );
}

/** Phần gấp lại được, mặc định đóng. */
export function Fold({ title, children, open }: { title: string; children: React.ReactNode; open?: boolean }) {
  return (
    <Collapsible.Root defaultOpen={open} lazyMount>
      <Collapsible.Trigger className="group inline-flex min-h-11 items-center gap-1.5 rounded-lg text-[14.5px] font-bold text-water hover:underline">
        {title} <span className="text-[13px] font-normal text-muted group-data-[state=open]:hidden">· bấm để mở</span>
      </Collapsible.Trigger>
      <Collapsible.Content className="pt-2">{children}</Collapsible.Content>
    </Collapsible.Root>
  );
}
