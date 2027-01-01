import { useEffect, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Download, ExternalLink, Link2, LoaderCircle, Save, Scissors, Sparkles } from "lucide-react";
import { get, send } from "@/lib/api";
import { cn } from "@/lib/cn";
import { bookedStatus, videoStatus } from "@/lib/status";
import { ago, num, vnd } from "@/lib/time";
import { Area } from "@/ui/Area";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Copy } from "@/ui/Copy";
import { Drawer } from "@/ui/Drawer";
import { Field } from "@/ui/Field";
import { Pick } from "@/ui/Pick";
import { Failed, Loading } from "@/ui/States";
import { say } from "@/ui/toast";

type Plan = { n: number; parts: [number, number][]; hooks?: string[]; by?: string; note?: string };
type Detail = {
  id: number; url: string; title: string; status: string; views?: number; created_at?: number; error: string; tries: number;
  has_file: boolean; has_source: boolean;
  caption: string; hashtags: string[]; caption_error: string;
  clip_start: number; clip_length: number; max_length: number; frames: { idx: number; sec: number }[];
  plan: Plan | null; parent_id?: number | null; part_index?: number | null; part_total?: number | null;
  job_id?: number | null; job_status?: string | null; job_schedule_ts?: number | null;
  product: Product | null;
  task: { label: string; running: boolean; ok: boolean | null; message: string } | null;
};
type Item = { title: string; image?: string; link: string; rate_bps?: number | null; error?: string; shop?: string; page?: string; price?: number | null; price_low?: number | null; price_high?: number | null; how?: string };
/** state: ok = xong · none = video gốc không gắn món · retry = lỗi, sẽ thử lại · failed = lỗi nhiều lần nên dừng. */
type Product = { state: "ok" | "none" | "retry" | "failed"; sub_id: string; tiktok?: Item | null; shopee?: Item | null; more?: number; error?: string; manual?: boolean };
type Run = (method: "POST" | "PUT", action: string, body?: unknown, done?: () => void) => void;

const clock = (sec: number) => `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;
/** Máy chủ trả số rất lớn khi cài đặt là «không cắt». */
const lengthText = (sec: number) => (sec > 3600 ? "tới hết video" : `${sec} giây`);
const working = (d?: Detail) => Boolean(d && (d.task?.running || d.status === "PROCESSING"));

function Note({ tone, children }: { tone: "danger" | "leaf" | "water" | "warn"; children: ReactNode }) {
  const look = { danger: "bg-danger-soft text-danger", leaf: "bg-leaf-soft text-leaf-deep", water: "bg-water-soft text-navy", warn: "bg-warn-soft text-warn" }[tone];
  return <div className={cn("flex items-start gap-2.5 rounded-xl px-4 py-3 text-[14.5px] font-semibold wrap-anywhere", look)}>{children}</div>;
}

function Caption({ d, run, busy }: { d: Detail; run: Run; busy: boolean }) {
  // null = chưa gõ gì: hiện theo máy chủ, AI viết xong là thấy ngay. Đang gõ dở thì giữ chữ của anh.
  const [draft, setDraft] = useState<{ text: string; tags: string } | null>(null);
  const text = draft?.text ?? d.caption;
  const tags = draft?.tags ?? d.hashtags.join(" ");
  const full = tags ? `${text}\n${tags}` : text;
  return (
    <Card>
      <CardHead title="Caption" hint="Bài xếp lịch sau khi lưu sẽ dùng caption này. Bài đã hẹn trên Buffer giữ caption cũ." />
      <div className="space-y-3 p-5">
        {d.caption_error ? <Note tone="danger"><CircleAlert size={18} className="mt-0.5 shrink-0" aria-hidden /> Lần AI viết gần nhất lỗi: {d.caption_error}</Note> : null}
        <Area label="Nội dung" rows={5} value={text} maxLength={5000} onChange={(e) => setDraft({ text: e.target.value, tags })} placeholder="Tự viết ở đây, hoặc bấm «AI viết»." />
        <Field label="Hashtag" value={tags} maxLength={1000} onChange={(e) => setDraft({ text, tags: e.target.value })} placeholder="#thoitrang #phoido" autoCapitalize="none" />
        <div className="flex flex-wrap items-center gap-2">
          <Button disabled={busy || !draft || !text.trim()} onClick={() => run("PUT", "caption", { caption: text, hashtags: tags }, () => setDraft(null))}><Save size={17} aria-hidden /> Lưu caption</Button>
          <Button tone="soft" disabled={busy || !d.has_file} onClick={() => { setDraft(null); run("POST", "caption"); }}><Sparkles size={17} aria-hidden /> {d.caption ? "AI viết lại" : "AI viết"}</Button>
          {text ? <Copy value={full} what="caption và hashtag" /> : null}
        </div>
        {draft && !busy ? <p className="text-[13.5px] text-muted">Có chữ chưa lưu. Bấm «AI viết» sẽ bỏ phần đang gõ.</p> : null}
      </div>
    </Card>
  );
}

function Cut({ d, run, busy }: { d: Detail; run: Run; busy: boolean }) {
  const [start, setStart] = useState(String(d.clip_start || ""));
  const [length, setLength] = useState(String(d.clip_length || ""));
  const at = Number(start) || 0;
  const bad = [start, length].some((v) => v && !/^\d+$/.test(v)) ? "Chỉ nhập số giây." : length && Number(length) > 0 && Number(length) < 5 ? "Độ dài ít nhất 5 giây." : "";
  const booked = d.job_id && bookedStatus(d.job_status, d.job_schedule_ts).text.startsWith("Hẹn");
  return (
    <Card>
      <CardHead title="Cắt lại video" hint={`Đang lấy từ ${d.clip_start ? clock(d.clip_start) : "đầu video"}, dài ${d.clip_length ? `${d.clip_length} giây` : `theo cài đặt chung (${lengthText(d.max_length)})`}.`} />
      <div className="space-y-3 p-5">
        {d.frames.length ? (
          <div className="grid grid-cols-4 gap-2 sm:grid-cols-6" role="group" aria-label="Chọn chỗ bắt đầu">
            {d.frames.map((f) => (
              <button key={f.idx} type="button" aria-pressed={at === f.sec} aria-label={`Bắt đầu từ ${clock(f.sec)}`} onClick={() => setStart(String(f.sec))} className={cn("relative overflow-hidden rounded-lg border-2", at === f.sec ? "border-leaf" : "border-transparent")}>
                <img src={`/viral/${d.id}/frame/${f.idx}`} alt="" loading="lazy" className="aspect-[9/12] w-full bg-soft object-cover" />
                <span className="tnum absolute inset-x-0 bottom-0 bg-navy/75 py-0.5 text-center text-[12.5px] font-bold text-white">{clock(f.sec)}</span>
              </button>
            ))}
          </div>
        ) : <p className="text-[14.5px] text-muted">Chưa có ảnh khung hình. Cắt lại một lần thì tool sẽ chụp sẵn để chọn.</p>}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Bắt đầu từ giây" inputMode="numeric" value={start} onChange={(e) => setStart(e.target.value.trim())} placeholder="0 = từ đầu" />
          <Field label="Dài bao nhiêu giây" inputMode="numeric" value={length} onChange={(e) => setLength(e.target.value.trim())} placeholder="Để trống = chung" />
        </div>
        {bad ? <p className="text-[14px] font-semibold text-danger">{bad}</p> : null}
        <p className="text-[13.5px] text-muted">
          {d.has_source ? "File gốc còn trên máy nên cắt khá nhanh." : "File gốc đã dọn nên tool phải tải lại trước khi cắt."}
          {" "}Cắt xong video được xử lý lại từ đầu, caption có thể được AI viết lại.
          {booked ? " Video này đang có bài đã hẹn trên Buffer." : ""}
        </p>
        <Button disabled={busy || Boolean(bad)} onClick={() => run("POST", "clip", { start: at, length: Number(length) || 0 })}><Scissors size={17} aria-hidden /> Cắt lại từ {clock(at)}</Button>
      </div>
    </Card>
  );
}

function Sale({ name, item, note }: { name: string; item: Item; note: string }) {
  const low = item.price_low ?? item.price;
  const price = low ? (item.price_high && item.price_high > low ? `${vnd(low)} đến ${vnd(item.price_high)}` : vnd(low)) : "";
  const facts = [price, item.rate_bps ? `hoa hồng ${num(item.rate_bps / 100)}%` : "", item.shop].filter(Boolean).join(" · ");
  return (
    <li className="grid grid-cols-[72px_minmax(0,1fr)] gap-3 border-t border-line py-3 first:border-t-0">
      {item.image ? <img src={item.image} alt="" loading="lazy" referrerPolicy="no-referrer" className="size-[72px] rounded-lg bg-soft object-cover" /> : <span className="size-[72px] rounded-lg bg-soft" />}
      <div className="min-w-0">
        <p className="text-[13.5px] font-bold text-leaf-deep">{name} <span className="font-semibold text-muted">· {note}</span></p>
        <p className="line-clamp-2 text-[14.5px] font-semibold wrap-anywhere">{item.title}</p>
        {facts ? <p className="tnum text-[13.5px] text-muted">{facts}</p> : null}
        {item.link ? (
          <div className="mt-1 flex flex-wrap items-center gap-1">
            <a href={item.page ?? item.link} target="_blank" rel="noreferrer" className="inline-flex min-h-9 items-center gap-1 rounded-lg px-2 text-[13px] font-bold text-water hover:bg-water-soft"><ExternalLink size={14} aria-hidden /> Xem món</a>
            <Copy value={item.link} what={`link hoa hồng ${name}`} />
          </div>
        ) : item.error ? <p className="mt-1 text-[13.5px] font-semibold text-warn">{item.error}</p> : null}
      </div>
    </li>
  );
}

function Sales({ d, run, busy }: { d: Detail; run: Run; busy: boolean }) {
  const [text, setText] = useState("");
  const p: Product = d.product ?? { state: "ok", sub_id: "" };
  const hint = p.manual ? `Link anh dán. Đơn về mang mã ${p.sub_id}.` : p.tiktok ? `Lấy từ giỏ hàng của video gốc. Đơn về mang mã ${p.sub_id}.` : undefined;
  return (
    <Card>
      <CardHead title="Món trong video" hint={hint} />
      <div className="px-5 py-3 text-[14.5px]">
        {p.tiktok || p.shopee ? (
          <ul>
            {p.tiktok ? <Sale name="TikTok" item={p.tiktok} note={p.manual ? "anh dán" : "đúng món trong video"} /> : null}
            {p.shopee ? <Sale name="Shopee" item={p.shopee} note={p.manual ? "anh dán" : p.shopee.how === "ma" ? "trùng mã hãng" : "AI so ảnh thấy cùng mẫu"} /> : null}
          </ul>
        ) : null}
        {!d.product ? <p className="text-muted">Chưa có món nào.</p> : null}
        {p.tiktok && !p.shopee && p.state === "ok" && !p.manual ? <p className="text-muted">Shopee: chưa thấy món nào chắc cùng mẫu nên để trống.</p> : null}
        {p.more ? <p className="text-muted">Video gốc còn gắn {p.more} món khác.</p> : null}
        {p.state === "none" ? <p className="text-muted">Video gốc không gắn món nào.</p> : null}
        {p.state === "retry" ? <p className="font-semibold text-warn">Chưa xong: {p.error}. Tool sẽ tự thử lại.</p> : null}
        {p.state === "failed" ? <p className="font-semibold text-danger">Thử nhiều lần vẫn lỗi: {p.error}.</p> : null}
        <form className="mt-3 space-y-2 border-t border-line pt-4" onSubmit={(e) => { e.preventDefault(); run("POST", "product", { text }, () => setText("")); }}>
          <Area label="Dán link món" rows={2} value={text} maxLength={4000} onChange={(e) => setText(e.target.value)} placeholder="Link sản phẩm Shopee hoặc TikTok Shop, dán cả hai cũng được" />
          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" disabled={busy || !text.trim()}><Link2 size={17} aria-hidden /> Gắn link</Button>
            {p.manual ? <Button type="button" tone="soft" disabled={busy} onClick={() => run("POST", "product/auto")}>Dùng lại món tool tự tìm</Button> : null}
          </div>
          <p className="text-[13.5px] text-muted">Thay hết món đang có ở trên. Bài đã đăng có link thì trang món đổi theo sau khoảng 1 phút.</p>
        </form>
      </div>
    </Card>
  );
}

const BY: Record<string, string> = { ai: "AI đọc lời thoại", boundary: "theo khoảng lặng và đổi cảnh", even: "chia đều" };

function Split({ d, run, busy }: { d: Detail; run: Run; busy: boolean }) {
  const [n, setN] = useState(String(d.plan?.n ?? 3));
  return (
    <Card>
      <CardHead title="Chia thành nhiều phần" hint="Tool tính chỗ cắt trước cho anh xem, bấm đồng ý mới cắt." />
      <div className="space-y-3 p-5">
        {d.plan ? (
          <>
            <ul className="space-y-1.5 text-[14.5px]">
              {d.plan.parts.map(([a, b], i) => (
                <li key={i}><b>Phần {i + 1}:</b> <span className="tnum">{clock(a)} → {clock(b)}</span>{d.plan?.hooks?.[i] && !["—", "kết"].includes(d.plan.hooks[i]) ? <span className="text-muted"> · {d.plan.hooks[i]}</span> : null}</li>
              ))}
            </ul>
            <p className="text-[13.5px] text-muted">Cách tính: {BY[d.plan.by ?? ""] ?? "chia đều"}. {d.plan.note}</p>
            <Button disabled={busy} onClick={() => run("POST", "split/apply")}><Scissors size={17} aria-hidden /> Cắt {d.plan.n} phần như trên</Button>
          </>
        ) : null}
        <div className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-2">
          <Pick label={d.plan ? "Tính lại với" : "Chia thành"} value={n} onChange={(v) => v && setN(v)} options={[2, 3, 4, 5, 6].map((k) => ({ value: String(k), label: `${k} phần` }))} />
          <Button tone="soft" disabled={busy || !d.has_source} onClick={() => run("POST", "split/propose", { n: Number(n) })}>Tính chỗ cắt</Button>
        </div>
        {!d.has_source ? <p className="text-[13.5px] text-muted">File gốc không còn trên máy (giữ 7 ngày). Bấm «Cắt lại» ở trên một lần để tải lại.</p> : null}
      </div>
    </Card>
  );
}

const PRESETS = [
  { value: "tu-chon", label: "Tool tự chọn" },
  { value: "safe", label: "Chỉnh nhẹ" },
  { value: "aggressive", label: "Chỉnh mạnh" },
  { value: "reels_short", label: "Bản ngắn, tối đa 45 giây" },
];

function Remake({ run, busy }: { run: Run; busy: boolean }) {
  const [preset, setPreset] = useState("tu-chon");
  return (
    <Card>
      <CardHead title="Làm lại bản chống trùng" hint="Chỉ cần khi muốn đổi mức chỉnh hình, tiếng. Làm trên bản đã xử lý." />
      <div className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-2 p-5">
        <Pick label="Mức chỉnh" value={preset} onChange={(v) => v && setPreset(v)} options={PRESETS} />
        <Button tone="soft" disabled={busy} onClick={() => run("POST", "reprocess", { preset: preset === "tu-chon" ? "" : preset })}>Làm lại</Button>
      </div>
    </Card>
  );
}

function Body({ d }: { d: Detail }) {
  const qc = useQueryClient();
  const act = useMutation({
    mutationFn: ({ method, action, body }: { method: "POST" | "PUT"; action: string; body?: unknown }) => send(`/api/admin/viral/${d.id}/${action}`, method, body),
    onSuccess: (r) => { say.ok(r.message); return qc.invalidateQueries({ queryKey: ["videos"] }); },
    onError: say.fail,
  });
  const run: Run = (method, action, body, done) => act.mutate({ method, action, body }, { onSuccess: done });
  const st = videoStatus(d.status);
  const status = d.status.toUpperCase();
  const busy = working(d) || act.isPending;
  const booked = d.job_status ? bookedStatus(d.job_status, d.job_schedule_ts) : null;
  // Đổi file thì link giữ nguyên: thêm dấu lượt chạy để trình duyệt không phát lại bản cũ.
  const version = d.task && !d.task.running ? d.task.message.length : 0;
  return (
    <>
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center gap-2"><Badge tone={st.tone}>{st.text}</Badge>{booked ? <Badge tone={booked.tone}>Bài #{d.job_id}: {booked.text}</Badge> : null}</div>
        <a href={d.url} target="_blank" rel="noreferrer" className="flex items-start gap-1.5 text-[15.5px] font-bold wrap-anywhere hover:text-leaf">{d.title || d.url}<ExternalLink size={14} className="mt-1 shrink-0 text-muted" aria-hidden /></a>
        <p className="text-[13.5px] text-muted">
          {d.views ? `${num(d.views)} lượt xem · ` : ""}về kho {ago(d.created_at)}
          {d.parent_id ? ` · phần ${d.part_index}/${d.part_total ?? "?"} của #${d.parent_id}` : ""}
          {d.tries > 1 ? ` · đã thử ${d.tries} lần` : ""}
        </p>
      </div>

      <div role="status" className="empty:hidden">
        {working(d) ? (
          <Note tone="water"><LoaderCircle size={18} className="mt-0.5 shrink-0 animate-spin" aria-hidden /> {d.task?.running ? `Đang chạy: ${d.task.label}.` : "Video đang được xử lý."} Đóng tờ này cũng được, tool vẫn làm tiếp.</Note>
        ) : d.task ? (
          <Note tone={d.task.ok ? "leaf" : "danger"}>{d.task.ok ? <CircleCheck size={18} className="mt-0.5 shrink-0" aria-hidden /> : <CircleAlert size={18} className="mt-0.5 shrink-0" aria-hidden />} {d.task.message}</Note>
        ) : null}
      </div>
      {status === "FAILED" || (status === "DUPLICATE" && d.error) ? (
        <Note tone={status === "FAILED" ? "danger" : "warn"}><CircleAlert size={18} className="mt-0.5 shrink-0" aria-hidden /> {status === "FAILED" ? "Lý do lỗi: " : "Lý do bỏ qua: "}{d.error || "tool không ghi lại."}</Note>
      ) : null}

      {d.has_file ? (
        <div className="space-y-2.5">
          <video key={version} controls playsInline preload="none" poster={`/viral/${d.id}/reup-thumb?v=${version}`} src={`/viral/${d.id}/reup-preview?v=${version}`} className="mx-auto max-h-[60dvh] w-full rounded-2xl bg-navy" />
          <a href={`/viral/${d.id}/phone`} className="flex min-h-11 items-center justify-center gap-2 rounded-xl bg-leaf-soft font-bold text-leaf-deep hover:bg-[#c2e8d3]"><Download size={18} aria-hidden /> Tải file</a>
        </div>
      ) : (
        <p className="rounded-xl bg-soft px-4 py-3 text-[14.5px] text-navy-2">
          {status === "DUPLICATE" ? "Video trùng nên tool đã xoá file." : "Chưa có file đã xử lý nên chưa xem, cắt hay cho AI viết caption được."}
        </p>
      )}

      <Sales d={d} run={run} busy={busy} />
      {status !== "DUPLICATE" ? <Caption d={d} run={run} busy={busy} /> : null}
      {d.has_file && status !== "POSTED" ? <Cut key={`cat-${d.clip_start}-${d.clip_length}`} d={d} run={run} busy={busy} /> : null}
      {d.has_file && status !== "POSTED" && !d.parent_id ? <Split key={`chia-${d.plan?.n}`} d={d} run={run} busy={busy} /> : null}
      {d.has_file && status !== "POSTED" ? <Remake run={run} busy={busy} /> : null}
    </>
  );
}

/** Tờ chi tiết một video: xem, lý do lỗi, caption, cắt lại, chia phần. */
export function VideoSheet({ id, onClose }: { id: number | null; onClose: () => void }) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["videos", "one", id],
    queryFn: () => get<Detail>(`/api/admin/viral/${id}`),
    enabled: id != null,
    refetchInterval: (s) => (working(s.state.data) ? 3000 : false),
  });
  const busy = working(q.data);
  useEffect(() => { if (!busy) qc.invalidateQueries({ queryKey: ["videos", "list"] }); }, [busy, qc]);
  return (
    <Drawer open={id != null} onClose={onClose} title={`Video #${id ?? ""}`}>
      {q.isPending ? <Loading rows={6} /> : q.isError ? <Failed error={q.error} retry={() => q.refetch()} /> : <Body key={q.data.id} d={q.data} />}
    </Drawer>
  );
}
