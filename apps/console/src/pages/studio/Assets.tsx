import { useState } from "react";
import { Music, Upload as UploadIcon } from "lucide-react";
import { mmss, studioForm, studioUrl, useAssets, useDo, type Asset } from "@/lib/studio";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { FilePick } from "./Upload";

const KINDS = [{ value: "", label: "Tất cả" }, { value: "video", label: "Video" }, { value: "image", label: "Ảnh, logo" }, { value: "audio", label: "Âm thanh" }];
const ORIGIN: Record<string, string> = { reup: "Video lấy về", upload: "Tự đưa lên", brand: "Nguyên liệu", dub: "Lồng tiếng", ai: "AI tạo" };

function Preview({ a }: { a: Asset }) {
  const src = studioUrl.asset(a.id);
  if (a.kind === "image") return <img src={src} alt={a.title ?? ""} loading="lazy" className="h-full w-full object-contain" />;
  if (a.kind === "audio") return <div className="flex h-full flex-col items-center justify-center gap-2 p-3 text-muted"><Music size={24} aria-hidden /><audio src={src} controls preload="none" className="w-full" /></div>;
  return <video src={src} preload="none" muted controls className="h-full w-full object-contain" />;
}

export function StudioAssets() {
  const f = useFilters();
  const kind = KINDS.some((k) => k.value === f.get("loc")) ? f.get("loc") : "";
  const q = useAssets(kind);
  const [file, setFile] = useState<File | null>(null);
  const add = useDo((x: File) => { const form = new FormData(); form.append("file", x); form.append("brand", "true"); return studioForm("/upload", form).then(() => setFile(null)); }, "Đã đưa vào kho nguyên liệu.");
  const items = q.data?.assets ?? [];
  return (
    <Page title="Nguyên liệu dựng" about="Logo, đoạn mở đầu, đoạn kết, nhạc nền và video nguồn. Đưa lên một lần, dùng lại cho mọi dự án.">
      <Card>
        <CardHead title="Thêm nguyên liệu" hint="Logo, đoạn mở đầu, đoạn kết hoặc nhạc. Video cần dựng thì đưa lên ở màn Dự án dựng." />
        <div className="flex flex-wrap items-end gap-3 p-5">
          <FilePick accept="video/*,audio/*,image/*" label="Chọn ảnh, nhạc hoặc video…" file={file} onFile={setFile} />
          <Button busy={add.isPending} disabled={!file} onClick={() => file && add.mutate(file)}><UploadIcon size={16} aria-hidden /> Đưa vào kho</Button>
        </div>
      </Card>
      <Segments label="Lọc theo loại" items={KINDS} value={kind} onChange={(v) => f.set({ loc: v })} />
      {q.isPending ? <Card><Loading rows={5} /></Card> : q.isError ? <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
        : items.length === 0 ? <Card><Empty title="Chưa có nguyên liệu nào" /></Card> : (
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {items.map((a) => (
              <li key={a.id} className="min-w-0 overflow-hidden rounded-2xl border border-line bg-card shadow-card">
                <div className="aspect-video bg-soft"><Preview a={a} /></div>
                <div className="p-3.5">
                  <p className="line-clamp-2 text-[14.5px] font-bold wrap-anywhere">{a.title || `Nguyên liệu #${a.id}`}</p>
                  <p className="mt-0.5 text-[13px] text-muted wrap-anywhere">{[`#${a.id}`, ORIGIN[a.origin] ?? a.origin, a.duration ? mmss(a.duration) : "", a.width ? `${a.width}×${a.height}` : "", a.credit ?? ""].filter(Boolean).join(" · ")}</p>
                </div>
              </li>
            ))}
          </ul>
        )}
    </Page>
  );
}
