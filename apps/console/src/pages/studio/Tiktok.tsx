import { useState } from "react";
import { Check, Film, Search } from "lucide-react";
import { cn } from "@/lib/cn";
import { num } from "@/lib/time";
import { DEFAULT_TECHNIQUES, mmss, studioSend, useDo, useSetup, type Techniques } from "@/lib/studio";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Field } from "@/ui/Field";
import { Pick } from "@/ui/Pick";
import { JobsPanel, TechniquePicker } from "./parts";
import { channelOptions } from "./Upload";

type Item = { id: string; url: string; title: string; views: number | null; duration: number | null; thumbnail: string | null; taken: boolean };
const KEY = "console.tiktok-da-gui";

/** Việc vừa gửi, nhớ trong trình duyệt để tải lại trang vẫn theo dõi được. Trình duyệt chặn lưu thì chỉ mất phần nhớ. */
function sentBefore(): number[] {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(v) ? v.filter((x): x is number => Number.isInteger(x)).slice(0, 100) : [];
  } catch { return []; }
}
function remember(ids: number[]) {
  try { localStorage.setItem(KEY, JSON.stringify(ids)); } catch { /* không lưu được thì thôi */ }
}

function ItemCard({ it, on, toggle }: { it: Item; on: boolean; toggle: () => void }) {
  const [broken, setBroken] = useState(false);
  return (
    <li className="min-w-0">
      <button type="button" aria-pressed={on} onClick={toggle} className={cn("flex h-full w-full flex-col overflow-hidden rounded-2xl border-2 bg-card text-left shadow-card", on ? "border-leaf" : "border-line")}>
        <span className="relative block aspect-[9/16] max-h-72 w-full bg-navy">
          {it.thumbnail && !broken ? <img src={it.thumbnail} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(true)} className="h-full w-full object-cover" /> : <span className="grid h-full place-items-center text-mint"><Film size={28} aria-hidden /></span>}
          <span className={cn("absolute left-2 top-2 grid h-7 w-7 place-items-center rounded-lg border-2", on ? "border-leaf bg-leaf text-white" : "border-white bg-navy/50")}>{on ? <Check size={17} strokeWidth={3} aria-hidden /> : null}</span>
          {it.taken ? <span className="absolute right-2 top-2"><Badge tone="leaf">Đã lấy</Badge></span> : null}
        </span>
        <span className="p-3">
          <span className="line-clamp-2 text-[14px] font-semibold wrap-anywhere">{it.title || "Không có tiêu đề"}</span>
          <span className="tnum mt-1 block text-[13px] text-muted">{[it.views != null ? `${num(it.views)} lượt xem` : "", it.duration ? mmss(it.duration) : ""].filter(Boolean).join(" · ")}</span>
        </span>
      </button>
    </li>
  );
}

export function StudioTiktok() {
  const setup = useSetup();
  const channels = setup.data?.channels ?? [];
  const templates = (setup.data?.templates ?? []).filter((t) => t.kind !== "ab_montage");
  const [url, setUrl] = useState("");
  const [limit, setLimit] = useState("10");
  const [items, setItems] = useState<Item[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [channel, setChannel] = useState("");
  const [template, setTemplate] = useState("-");
  const [tech, setTech] = useState<Techniques>(DEFAULT_TECHNIQUES);
  const [sent, setSent] = useState<number[]>(sentBefore);
  const keep = (ids: number[]) => { setSent(ids); remember(ids); };

  const scan = useDo(() => studioSend<{ items: Item[] }>("/tiktok/scan", "POST", { url: url.trim(), limit: Math.max(1, Math.min(30, Number(limit) || 10)) }).then((r) => { setItems(r.items); setPicked(new Set()); return r.items.length; }), (n) => `Tìm thấy ${n} video.`);
  const take = useDo(() => studioSend<{ count: number; task_ids: number[] }>("/tiktok/take", "POST", {
    items: (items ?? []).filter((i) => picked.has(i.url)).map((i) => ({ url: i.url, title: i.title })),
    channel_id: channel === "manual" ? null : Number(channel), template_id: template === "-" ? null : Number(template), techniques: tech,
  }).then((r) => {
    setItems((xs) => (xs ?? []).map((i) => (picked.has(i.url) ? { ...i, taken: true } : i)));
    setPicked(new Set());
    keep([...r.task_ids, ...sent].slice(0, 100));
    return r.count;
  }), (n) => `Đã nhận ${n} video, đang tải và dựng.`);

  const fresh = (items ?? []).filter((i) => !i.taken);
  const toggle = (u: string) => setPicked((s) => { const n = new Set(s); if (!n.delete(u)) n.add(u); return n; });
  return (
    <Page title="Lấy video từ TikTok" about="Dán link kênh hoặc link một video, chọn video cần lấy, tool tải về rồi dựng.">
      <Card>
        <CardHead title="Quét link" hint="Chỉ đọc danh sách, chưa tải gì. Quét một kênh mất khoảng 10 đến 40 giây; quét dồn dập thì TikTok có thể chặn tạm." />
        <form className="flex flex-wrap items-end gap-3 p-5" onSubmit={(e) => { e.preventDefault(); if (url.trim()) scan.mutate(); }}>
          <Field label="Link TikTok" placeholder="https://www.tiktok.com/@ten_kenh" value={url} onChange={(e) => setUrl(e.target.value)} wrapClass="basis-full sm:min-w-72 sm:flex-1 sm:basis-0" />
          <Field label="Số video (tối đa 30)" type="number" min={1} max={30} value={limit} onChange={(e) => setLimit(e.target.value)} wrapClass="w-40" />
          <Button type="submit" busy={scan.isPending} disabled={!url.trim()}><Search size={16} aria-hidden /> Quét</Button>
        </form>
      </Card>
      {sent.length ? <JobsPanel ids={sent} title="Video đã gửi dựng" onHide={() => keep([])} /> : null}
      {items && items.length === 0 ? <Card><p className="p-5 text-[14.5px] text-muted">Link này không có video nào.</p></Card> : null}
      {items?.length ? (<>
        <Card>
          <CardHead title="Kỹ thuật dựng" hint="Áp cho mọi video chọn bên dưới. Video lấy từ TikTok luôn tự ghi nguồn @kênh." />
          <div className="p-5"><TechniquePicker value={tech} onChange={setTech} /></div>
        </Card>
        <div className="flex flex-wrap items-center gap-2 text-[14.5px]">
          <p className="mr-auto">{items.length} video, đã chọn <b className="tnum">{picked.size}</b></p>
          <Button size="sm" tone="soft" disabled={!fresh.length} onClick={() => setPicked(new Set(fresh.map((i) => i.url)))}>Chọn hết video chưa lấy ({fresh.length})</Button>
          <Button size="sm" tone="ghost" disabled={!picked.size} onClick={() => setPicked(new Set())}>Bỏ chọn</Button>
        </div>
        <ul className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">{items.map((it) => <ItemCard key={it.url} it={it} on={picked.has(it.url)} toggle={() => toggle(it.url)} />)}</ul>
        {/* Điện thoại: nằm cuối danh sách; màn rộng: dính đáy để chọn tới đâu cũng bấm được. */}
        <div className="sm:h-24" aria-hidden />
        <div className="rounded-2xl border border-line bg-card px-5 py-3 shadow-pop sm:fixed sm:inset-x-0 sm:bottom-0 sm:z-30 sm:rounded-none lg:left-[272px]">
          <div className="flex flex-wrap items-end gap-3">
            <Pick label="Đăng lên" className="w-full sm:w-64" value={channel} onChange={setChannel} placeholder="Chọn nơi đăng" options={channelOptions(channels)} />
            <Pick label="Mẫu dựng" className="w-full sm:w-56" value={template} onChange={setTemplate} options={[{ value: "-", label: channel && channel !== "manual" ? "Mẫu của kênh" : "Mẫu cơ bản" }, ...templates.map((t) => ({ value: String(t.id), label: t.name }))]} />
            <Button className="sm:ml-auto" busy={take.isPending} disabled={!picked.size || !channel} onClick={() => take.mutate()}>Tải và dựng {picked.size} video</Button>
          </div>
        </div>
      </>) : null}
    </Page>
  );
}
