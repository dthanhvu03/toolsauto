import { useEffect, useRef, useState } from "react";
import { Upload as UploadIcon } from "lucide-react";
import { DEFAULT_TECHNIQUES, studioForm, useDo, type Channel, type Techniques } from "@/lib/studio";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Field } from "@/ui/Field";
import { Pick } from "@/ui/Pick";
import { Segments } from "@/ui/Segments";
import { Fold, TechniquePicker } from "./parts";

/** Nút chọn một file từ máy, hiện tên file đã chọn. */
export function FilePick({ accept, label, file, onFile, disabled }: { accept: string; label: string; file: File | null; onFile: (f: File | null) => void; disabled?: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { if (!file && input.current) input.current.value = ""; }, [file]);
  return (
    <>
      <input ref={input} type="file" accept={accept} className="hidden" aria-label={label} onChange={(e) => onFile(e.target.files?.[0] ?? null)} />
      <button type="button" disabled={disabled} onClick={() => input.current?.click()} className="min-h-11 w-full min-w-0 truncate rounded-xl border border-dashed border-leaf bg-paper px-4 text-left text-[15px] font-semibold hover:bg-leaf-soft disabled:opacity-55 sm:w-72">{file?.name ?? label}</button>
    </>
  );
}

export const channelOptions = (channels: Channel[]) => [{ value: "manual", label: "Đăng tay, không qua Buffer", hint: "Duyệt xong tải video về tự đăng" }, ...channels.map((c) => ({ value: String(c.id), label: c.name }))];

/** Đưa một video từ máy vào dựng. */
export function UploadVideo({ channels }: { channels: Channel[] }) {
  const [file, setFile] = useState<File | null>(null);
  const [channel, setChannel] = useState("");
  const [kind, setKind] = useState("cua-toi");
  const [credit, setCredit] = useState("");
  const [tech, setTech] = useState<Techniques>(DEFAULT_TECHNIQUES);
  useEffect(() => { if (channels.length === 1) setChannel((c) => c || String(channels[0].id)); }, [channels]);
  const run = useDo((f: File) => {
    const form = new FormData();
    form.append("file", f);
    if (channel !== "manual") form.append("channel_id", channel);
    if (kind === "suu-tam") { form.append("collected", "true"); if (credit.trim()) form.append("credit", credit.trim()); }
    form.append("techniques", JSON.stringify(tech));
    return studioForm("/upload", form).then(() => setFile(null));
  }, "Đã nhận video, đang dựng.");
  return (
    <Card>
      <CardHead title="Đưa video vào dựng" hint="Chọn video trên máy và nơi sẽ đăng. Dựng xong video nằm ở «Chờ duyệt», chưa đăng gì." />
      <div className="space-y-4 p-5">
        <div className="flex flex-wrap items-end gap-3">
          <FilePick accept="video/*" label="Chọn video…" file={file} onFile={setFile} />
          <Pick label="Đăng lên" className="w-full sm:w-72" value={channel} onChange={setChannel} placeholder="Chọn nơi đăng" options={channelOptions(channels)} />
          <Button busy={run.isPending} disabled={!file || !channel} onClick={() => file && run.mutate(file)}><UploadIcon size={16} aria-hidden /> Đưa vào dựng</Button>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <Segments label="Nguồn video" value={kind} onChange={setKind} items={[{ value: "cua-toi", label: "Video của tôi" }, { value: "suu-tam", label: "Video sưu tầm" }]} />
          {kind === "suu-tam" ? <Field label="Nguồn video" hideLabel placeholder="Nguồn: @kênh gốc" value={credit} onChange={(e) => setCredit(e.target.value)} wrapClass="w-full sm:w-60" /> : null}
        </div>
        <Fold title="Kỹ thuật dựng"><TechniquePicker value={tech} onChange={setTech} /></Fold>
      </div>
    </Card>
  );
}
