import { useEffect, useState, type MouseEvent, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Scissors, Trash2 } from "lucide-react";
import { cn } from "@/lib/cn";
import { cutRange, lutName, MAKING, mmss, PROJECT, round2, studioGet, studioSend, studioUrl, useDo, useSetup, type Asset, type Clip, type ProjectDetail, type Spec, type SubLine } from "@/lib/studio";
import { Page } from "@/shell/Page";
import { Area } from "@/ui/Area";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Field } from "@/ui/Field";
import { Pick } from "@/ui/Pick";
import { Failed, Loading } from "@/ui/States";
import { Tick } from "@/ui/Tick";
import { ManualPost, Tags } from "./parts";
import { channelOptions } from "./Upload";

const LANG: Record<string, string> = { zh: "Trung", en: "Anh", ja: "Nhật", ko: "Hàn", th: "Thái", id: "Indonesia", es: "Tây Ban Nha", fr: "Pháp", de: "Đức", ru: "Nga", pt: "Bồ Đào Nha", hi: "Hindi", vi: "Việt" };
const words = (s: string) => s.split(/\s+/).filter(Boolean);
const cuts = (clips: Clip[]) => JSON.stringify(clips.map((c) => [c.asset, c.start, c.end]));

function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return <Card><CardHead title={title} hint={hint} /><div className="p-5">{children}</div></Card>;
}

/** Dải khung hình: phần tối là bị bỏ. Bấm hai điểm để chọn khoảng, hoặc gõ giây từng đoạn. */
function Clips({ clips, main, assets, disabled, canFlip, onChange }: { clips: Clip[]; main: Asset; assets: Asset[]; disabled: boolean; canFlip: boolean; onChange: (c: Clip[]) => void }) {
  const dur = main.duration ?? 0;
  const [mark, setMark] = useState<[number, number | null] | null>(null);
  const pct = (t: number) => `${dur ? (t / dur) * 100 : 0}%`;
  const gaps: [number, number][] = [];
  let cursor = 0;
  for (const [a, b] of clips.filter((c) => c.asset === main.id).map((c) => [c.start, c.end ?? dur] as const).sort((x, y) => x[0] - y[0])) {
    if (a > cursor) gaps.push([cursor, a]);
    cursor = Math.max(cursor, b);
  }
  if (cursor < dur) gaps.push([cursor, dur]);
  const pick = (e: MouseEvent<HTMLDivElement>) => {
    if (disabled || !dur) return;
    const r = e.currentTarget.getBoundingClientRect();
    const t = round2(((e.clientX - r.left) / r.width) * dur);
    setMark((m) => (!m || m[1] !== null ? [t, null] : [m[0], t]));
  };
  const set = (i: number, patch: Partial<Clip>) => onChange(clips.map((c, k) => (k === i ? { ...c, ...patch } : c)));
  const [a, b] = mark ?? [0, null];
  return (
    <div>
      <div onClick={pick} className={cn("relative h-16 overflow-hidden rounded-xl bg-navy", !disabled && "cursor-crosshair")} style={{ backgroundImage: `url(${studioUrl.strip(main.id)})`, backgroundSize: "100% 100%" }}>
        {gaps.map(([x, y]) => <div key={x} className="absolute inset-y-0 bg-navy/80" style={{ left: pct(x), width: pct(y - x) }} />)}
        {mark ? <div className="absolute inset-y-0 border-x-2 border-danger bg-danger/40" style={{ left: pct(Math.min(a, b ?? a)), width: b === null ? 2 : pct(Math.abs(b - a)) }} /> : null}
      </div>
      <p className="tnum mt-1 flex justify-between text-[12.5px] text-muted"><span>0:00</span><span>{mmss(dur)}</span></p>
      {mark ? (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-[14px]">
          <span>Từ <b className="tnum">{mmss(Math.min(a, b ?? a))}</b>{b === null ? ", bấm thêm điểm cuối" : <> đến <b className="tnum">{mmss(Math.max(a, b))}</b></>}</span>
          {b !== null ? <Button size="sm" tone="danger" onClick={() => { onChange(cutRange(clips, main.id, dur, a, b)); setMark(null); }}><Scissors size={14} aria-hidden /> Bỏ khoảng này</Button> : null}
          <Button size="sm" tone="ghost" onClick={() => setMark(null)}>Huỷ chọn</Button>
        </div>
      ) : disabled ? null : <p className="text-[13px] text-muted">Bấm hai điểm trên dải hình để chọn khoảng cần bỏ, hoặc gõ giây bên dưới.</p>}
      <ul className="mt-3 space-y-2">
        {clips.map((c, i) => (
          <li key={i} className="flex flex-wrap items-center gap-2 text-[14px]">
            <span className="tnum w-5 text-muted">{i + 1}</span>
            {c.asset === main.id ? (<>
              <Field label={`Đoạn ${i + 1}: từ giây`} hideLabel type="number" step="0.1" min={0} value={c.start} disabled={disabled} onChange={(e) => set(i, { start: Math.max(0, Number(e.target.value)) })} wrapClass="w-24" />
              <span className="text-muted">đến</span>
              <Field label={`Đoạn ${i + 1}: tới giây`} hideLabel type="number" step="0.1" value={c.end ?? round2(dur)} disabled={disabled} onChange={(e) => set(i, { end: Number(e.target.value) })} wrapClass="w-24" />
              <span className="text-muted">giây</span>
              {canFlip ? <Tick checked={c.hflip} disabled={disabled} onChange={(v) => set(i, { hflip: v })}>Lật gương</Tick> : null}
            </>) : <Badge>{assets.find((x) => x.id === c.asset)?.title || `Nguyên liệu #${c.asset}`}</Badge>}
            {clips.length > 1 ? <button type="button" disabled={disabled} aria-label={`Bỏ đoạn ${i + 1}`} onClick={() => onChange(clips.filter((_, k) => k !== i))} className="ml-auto grid h-10 w-10 place-items-center rounded-lg text-danger hover:bg-danger-soft disabled:opacity-40"><Trash2 size={17} aria-hidden /></button> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Subtitles({ sub, lines, locked, disabled, onChange }: { sub: Spec["subtitles"]; lines: SubLine[]; locked: boolean; disabled: boolean; onChange: (s: Spec["subtitles"]) => void }) {
  if (!locked && !lines.length) return <p className="text-[14.5px] text-muted">Video không có lời thoại nên không có phụ đề.</p>;
  const edit = (i: number, text: string, original: string) => {
    const edits = { ...sub.edits };
    if (text === original) delete edits[String(i)]; else edits[String(i)] = text;
    onChange({ ...sub, edits });
  };
  return (
    <div>
      <Tick checked={sub.enabled} disabled={disabled} onChange={(v) => onChange({ ...sub, enabled: v })}>Hiện phụ đề trên video</Tick>
      {locked ? <p className="mt-2 rounded-xl bg-warn-soft px-4 py-3 text-[14px] text-warn">Đoạn cắt vừa đổi nên số câu bị lệch. Lưu và xuất lại trước, rồi sửa phụ đề.</p> : (<>
        <ol className="mt-2 max-h-96 space-y-1.5 overflow-y-auto pr-1">
          {lines.map((line, i) => (
            <li key={i} className="flex items-center gap-2">
              <span className="tnum w-20 shrink-0 text-[12.5px] text-muted">{mmss(line.start)} - {mmss(line.end)}</span>
              <Field label={`Câu ${i + 1}`} hideLabel value={sub.edits[String(i)] ?? line.text} disabled={disabled || !sub.enabled} placeholder="Đã bỏ câu này" onChange={(e) => edit(i, e.target.value, line.text)} wrapClass="flex-1" />
            </li>
          ))}
        </ol>
        <p className="mt-2 text-[13px] text-muted">Xoá trắng một câu là bỏ câu đó.</p>
      </>)}
    </div>
  );
}

function Volume({ label, value, disabled, onChange }: { label: string; value: number; disabled: boolean; onChange: (v: number) => void }) {
  return (
    <label className="grid grid-cols-[minmax(0,9rem)_minmax(0,1fr)_3.2rem] items-center gap-3 text-[14px]">
      <span className="wrap-anywhere">{label}</span>
      <input type="range" min={0} max={2} step={0.05} value={value} disabled={disabled} onChange={(e) => onChange(Number(e.target.value))} className="h-11 w-full accent-[#0a7f50]" />
      <span className="tnum text-right font-bold">{Math.round(value * 100)}%</span>
    </label>
  );
}

function Look({ spec, assets, luts, disabled, onChange }: { spec: Spec; assets: Asset[]; luts: string[]; disabled: boolean; onChange: (s: Spec) => void }) {
  const hook = spec.texts[0];
  const dubbed = spec.clips.find((c) => c.audio.length);
  const lut = spec.canvas.lut;
  const setHook = (text: string, end?: number) => {
    const base = hook ?? { text: "", start: 0, end: 3, pos: "top" as const, size: 72 };
    onChange({ ...spec, texts: text.trim() ? [{ ...base, text, end: end ?? base.end }, ...spec.texts.slice(1)] : spec.texts.slice(1) });
  };
  const setDub = (k: number, volume: number) => onChange({ ...spec, clips: spec.clips.map((c) => ({ ...c, audio: c.audio.map((a, j) => (j === k ? { ...a, volume } : a)) })) });
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_9rem]">
        <Field label="Câu chữ mở đầu" placeholder="Để trống là không có" value={hook?.text ?? ""} disabled={disabled} onChange={(e) => setHook(e.target.value)} />
        <Field label="Hiện mấy giây" type="number" min={1} step={0.5} value={hook?.end ?? 3} disabled={disabled || !hook} onChange={(e) => setHook(hook?.text ?? "", Number(e.target.value))} />
      </div>
      <Pick label="Tông màu" value={lut ?? "-"} disabled={disabled} onChange={(v) => onChange({ ...spec, canvas: { ...spec.canvas, lut: v === "-" ? null : v } })}
        options={[{ value: "-", label: "Màu gốc" }, ...luts.map((l) => ({ value: l, label: lutName(l) })), ...(lut && !luts.includes(lut) ? [{ value: lut, label: `${lutName(lut)} (không còn file)` }] : [])]} />
      <div>
        <Volume label="Tiếng gốc" value={spec.audio.original} disabled={disabled || !!dubbed} onChange={(v) => onChange({ ...spec, audio: { ...spec.audio, original: v } })} />
        {dubbed?.audio.map((a, k) => <Volume key={a.asset} label={k === 0 ? "Giọng lồng" : "Tiếng nền"} value={a.volume} disabled={disabled} onChange={(v) => setDub(k, v)} />)}
        {spec.audio.tracks.map((t, k) => <Volume key={k} label={`Nhạc: ${assets.find((x) => x.id === t.asset)?.title || `#${t.asset}`}`} value={t.volume} disabled={disabled} onChange={(v) => onChange({ ...spec, audio: { ...spec.audio, tracks: spec.audio.tracks.map((x, j) => (j === k ? { ...x, volume: v } : x)) } })} />)}
      </div>
    </div>
  );
}

type Ask = { title: string; body: string; action: string; run: () => void; tone?: "danger" | "leaf" };

function Work({ d }: { d: ProjectDetail }) {
  const p = d.project;
  const setup = useSetup();
  const [spec, setSpec] = useState(d.spec);
  const [caption, setCaption] = useState(p.caption ?? "");
  const [tags, setTags] = useState((p.hashtags ?? []).join(" "));
  const [channel, setChannel] = useState(d.channel ? String(d.channel.id) : "manual");
  const [template, setTemplate] = useState(d.template ? String(d.template.id) : "-");
  const [n, setN] = useState("3");
  const [ask, setAsk] = useState<Ask | null>(null);
  const path = `/projects/${p.id}`;
  const text = { caption, hashtags: words(tags) };
  const channelId = channel === "manual" ? null : Number(channel);
  const save = useDo(() => studioSend(`${path}/spec`, "PUT", { spec }), "Đã lưu, đang xuất lại video.");
  // Máy chủ hiểu kênh 0 là đăng tay.
  const meta = useDo(() => studioSend(path, "PATCH", { ...text, channel_id: channelId ?? 0 }), "Đã lưu caption và nơi đăng.");
  const approve = useDo(() => studioSend(`${path}/approve`, "POST", text), d.channel ? "Đã duyệt, đang chuyển sang Buffer." : "Đã duyệt. Tải video về để đăng tay.");
  const reject = useDo(() => studioSend(`${path}/reject`, "POST", { reason: "" }), "Đã bỏ dự án.");
  const redub = useDo(() => studioSend(`${path}/redub`, "POST"), "Đang lồng tiếng lại, dự án mới hiện ở màn Dự án dựng.");
  const remake = useDo(() => studioSend(`${path}/recompose`, "POST", { template_id: template === "-" ? null : Number(template), channel_id: channelId }), "Đang dựng lại bằng mẫu mới, dự án mới hiện ở màn Dự án dựng.");
  const variants = useDo(() => studioSend<{ note: string }>(`${path}/variants`, "POST", { n: Number(n) }), (r) => r.note || "Đang dựng biến thể.");

  const manual = !d.channel;
  const locked = !p.editable;
  const dirty = JSON.stringify(spec) !== JSON.stringify(d.spec);
  const channelDirty = channel !== (d.channel ? String(d.channel.id) : "manual");
  const block = channelDirty ? "bấm «Lưu caption và nơi đăng» trước" : dirty ? "lưu và xuất lại video trước" : !caption.trim() ? "chưa có caption" : "";
  // Đã xuất xong (phim từ audio dừng ở bước này) thì xem được ngay, không báo «Đang dựng».
  const making = MAKING.includes(p.status) && !(p.status === "RENDERED" && p.rendered_at);
  const kept = spec.clips.reduce((s, c) => s + Math.max(0, (c.end ?? d.assets.find((a) => a.id === c.asset)?.duration ?? 0) - c.start), 0);
  const lang = d.dub?.speech_lang ? LANG[d.dub.speech_lang] ?? d.dub.speech_lang : "";
  const foreign = !!d.dub?.has_speech && !!d.dub.speech_lang && d.dub.speech_lang !== "vi" && !d.dub.dubbed;
  const askRedub = () => setAsk({ title: "Dịch và lồng tiếng lại?", action: "Lồng tiếng lại", tone: "leaf", body: "Tool dựng một dự án mới có tiếng Việt, giữ caption và kỹ thuật. Dự án này chuyển sang «Đã bỏ».", run: () => redub.mutate() });

  return (<>
    <div className="flex flex-wrap items-center gap-2 text-[14.5px]">
      <Badge tone={PROJECT[p.status].tone}>{PROJECT[p.status].text}</Badge>
      <span className="text-muted">{d.channel?.name ?? "Đăng tay"} · mẫu {d.template?.name ?? "cơ bản"} · {mmss(p.duration)}</span>
      <Tags tags={p.tags ?? []} />
    </div>
    {p.error ? <p className="rounded-xl bg-danger-soft px-4 py-3 text-[14.5px] font-semibold text-danger wrap-anywhere" role="alert">{p.error}</p> : null}
    {foreign || (d.dub?.dubbed && d.dub.can_redub) ? (
      <div className={cn("flex flex-wrap items-center gap-3 rounded-xl px-4 py-3 text-[14.5px]", foreign ? "bg-warn-soft text-warn" : "bg-soft")}>
        <p className="min-w-0 flex-1 basis-60">{foreign ? `Video nói tiếng ${lang} nhưng chưa lồng tiếng Việt${d.dub?.reason ? ` (lần trước: ${d.dub.reason})` : ""}.` : `Đã lồng tiếng Việt từ tiếng ${lang}. Bản dịch hoặc giọng chưa ưng thì lồng lại.`}</p>
        {d.dub?.can_redub ? <Button size="sm" tone="soft" busy={redub.isPending} onClick={askRedub}>Lồng tiếng lại</Button> : null}
      </div>
    ) : null}
    {locked ? <p className="rounded-xl bg-soft px-4 py-3 text-[14.5px]">{!manual ? "Video đã chuyển sang Buffer nên ở đây chỉ xem. Đổi giờ hoặc gỡ lịch ở màn Lịch đăng." : p.status === "POSTED" ? "Video đăng tay, đã đăng." : p.status === "APPROVED" ? "Đã duyệt để đăng tay: tải video, chép caption, đăng xong bấm «Đã đăng»." : "Dự án này chỉ xem, không sửa được nữa."}</p> : null}

    <div className="grid items-start gap-5 xl:grid-cols-[340px_minmax(0,1fr)]">
      <div className="space-y-3 xl:sticky xl:top-6">
        {p.rendered_at && !making ? <video key={p.rendered_at} src={studioUrl.video(p.id, p.rendered_at)} controls playsInline preload="metadata" className="mx-auto aspect-[9/16] max-h-[68vh] w-full rounded-2xl bg-navy" />
          : <div className="mx-auto grid aspect-[9/16] max-h-[68vh] w-full place-items-center rounded-2xl bg-navy text-[15px] text-mint">{making ? "Đang dựng…" : "Chưa có video"}</div>}
        {!locked ? <Button className="w-full" disabled={!dirty} busy={save.isPending} onClick={() => save.mutate()}>{dirty ? `Lưu và xuất lại (${mmss(kept)})` : "Chưa có thay đổi"}</Button> : null}
        {p.status === "REVIEW" ? (<>
          <div className="flex gap-2">
            <Button className="flex-1" tone="navy" disabled={!!block} busy={approve.isPending} onClick={() => approve.mutate()}>{manual ? "Duyệt để đăng tay" : "Duyệt, gửi Buffer"}</Button>
            <Button tone="danger" busy={reject.isPending} onClick={() => setAsk({ title: `Bỏ dự án #${p.id}?`, action: "Bỏ dự án", body: "Video này sẽ không được đăng.", run: () => reject.mutate() })}>Bỏ</Button>
          </div>
          {block ? <p className="text-[13.5px] text-warn">Chưa duyệt được: {block}.</p> : null}
        </>) : null}
        {manual && p.status === "APPROVED" ? <ManualPost id={p.id} caption={p.caption} hashtags={p.hashtags ?? []} /> : null}
      </div>

      <div className="min-w-0 space-y-5">
        <Section title="Caption và nơi đăng">
          <div className="space-y-3">
            <Area label="Caption" value={caption} disabled={locked} className="min-h-32" onChange={(e) => setCaption(e.target.value)} />
            <Field label="Hashtag, cách nhau dấu cách" value={tags} disabled={locked} onChange={(e) => setTags(e.target.value)} />
            <div className="flex flex-wrap items-end gap-3">
              <Pick label="Đăng lên" className="w-full sm:w-72" value={channel} disabled={locked} onChange={setChannel} options={channelOptions(setup.data?.channels ?? [])} />
              <Button tone="soft" disabled={locked} busy={meta.isPending} onClick={() => meta.mutate()}>Lưu caption và nơi đăng</Button>
            </div>
          </div>
        </Section>
        {d.asset?.kind === "video" ? <Section title="Đoạn cắt" hint="Phần tối trên dải hình là phần bị bỏ."><Clips clips={spec.clips} main={d.asset} assets={d.assets} disabled={locked} canFlip={d.variants_allowed} onChange={(clips) => setSpec({ ...spec, clips })} /></Section> : null}
        <Section title="Phụ đề"><Subtitles sub={spec.subtitles} lines={d.subtitle_lines} locked={cuts(spec.clips) !== cuts(d.spec.clips)} disabled={locked} onChange={(subtitles) => setSpec({ ...spec, subtitles })} /></Section>
        <Section title="Chữ, màu và âm thanh"><Look spec={spec} assets={d.assets} luts={d.luts} disabled={locked} onChange={setSpec} /></Section>
        {d.variants_allowed ? (
          <Section title="Biến thể để thử" hint="Mỗi bản khác nhau về lật hình, tông màu hoặc thứ tự đoạn, dùng chung caption. Duyệt một bản thì các bản còn lại tự bỏ.">
            {d.group.members.length > 1 ? <ul className="mb-3 flex flex-wrap gap-2">{d.group.members.map((m) => (
              <li key={m.id}><Link to={`/du-an-dung/${m.id}`} aria-current={m.id === p.id ? "page" : undefined} className={cn("inline-flex min-h-9 items-center gap-2 rounded-lg border px-3 text-[13.5px] font-bold", m.id === p.id ? "border-leaf bg-leaf-soft" : "border-line hover:bg-soft")}>#{m.id} {m.is_root ? "bản gốc" : [m.look[0] ? "lật" : "", m.look[1] ? lutName(m.look[1]) : ""].filter(Boolean).join(", ")} <Badge tone={PROJECT[m.status].tone}>{PROJECT[m.status].text}</Badge></Link></li>
            ))}</ul> : null}
            <div className="flex flex-wrap items-end gap-3">
              <Pick label="Số biến thể" className="w-40" value={n} onChange={setN} options={["1", "2", "3", "4", "5"].map((v) => ({ value: v, label: `${v} bản` }))} />
              <Button tone="soft" busy={variants.isPending} onClick={() => variants.mutate()}>Dựng biến thể</Button>
            </div>
          </Section>
        ) : null}
        {!locked ? (
          <Section title="Đổi mẫu dựng" hint="Tool dựng dự án mới từ cùng video gốc; dự án này chuyển sang «Đã bỏ».">
            <div className="flex flex-wrap items-end gap-3">
              <Pick label="Mẫu dựng" className="w-full sm:w-72" value={template} onChange={setTemplate} options={[{ value: "-", label: "Mẫu cơ bản" }, ...(setup.data?.templates ?? []).map((t) => ({ value: String(t.id), label: t.name }))]} />
              <Button tone="soft" disabled={template === (d.template ? String(d.template.id) : "-")} busy={remake.isPending} onClick={() => setAsk({ title: "Dựng lại bằng mẫu này?", action: "Dựng lại", tone: "leaf", body: "Phần sửa chưa lưu ở đây sẽ mất. Dự án này chuyển sang «Đã bỏ».", run: () => remake.mutate() })}>Dựng lại</Button>
            </div>
          </Section>
        ) : null}
      </div>
    </div>
    <Confirm open={!!ask} onClose={() => setAsk(null)} title={ask?.title ?? ""} action={ask?.action ?? ""} tone={ask?.tone ?? "danger"} cancel="Thôi" onConfirm={() => { ask?.run(); setAsk(null); }}><p>{ask?.body}</p></Confirm>
  </>);
}

export function StudioEditor() {
  const id = Number(useParams().id);
  const q = useQuery({
    queryKey: ["dung", "mot-du-an", id],
    queryFn: () => studioGet<ProjectDetail>(`/projects/${id}`),
    refetchInterval: (s) => (s.state.data && MAKING.includes(s.state.data.project.status) ? 4_000 : false),
  });
  useEffect(() => { window.scrollTo(0, 0); }, [id]);
  const p = q.data?.project;
  return (
    <Page title={`Dự án #${id}`} action={<Link to="/du-an-dung" className="inline-flex min-h-11 items-center gap-2 rounded-xl px-3 font-bold text-water hover:bg-water-soft"><ArrowLeft size={17} aria-hidden /> Mọi dự án</Link>}>
      {q.isPending ? <Card><Loading rows={8} /></Card> : q.isError || !p ? <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
        /* Chỉ nạp lại ô nhập khi có bản xuất mới hoặc đổi trạng thái, không đè chỗ đang gõ mỗi lần hỏi lại. */
        : <Work key={`${p.id}-${p.status}-${p.rendered_at}`} d={q.data} />}
    </Page>
  );
}
