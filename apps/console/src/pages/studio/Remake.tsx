import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { studioForm, studioGet, useDo, useSetup } from "@/lib/studio";
import { Page } from "@/shell/Page";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Field } from "@/ui/Field";
import { Pick } from "@/ui/Pick";
import { Segments } from "@/ui/Segments";
import { Failed, Loading } from "@/ui/States";
import { Tick } from "@/ui/Tick";
import { JobsPanel } from "./parts";
import { FilePick, channelOptions } from "./Upload";

type Choice = { value: string; label: string };
type Options = { max_sec: number; characters: Choice[]; outfits: Choice[] };
const KEY = "console.muse-da-gui";

/** Việc vừa gửi, nhớ trong trình duyệt để tải lại trang vẫn theo dõi được. */
function sentBefore(): number[] {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(v) ? v.filter((x): x is number => Number.isInteger(x)).slice(0, 20) : [];
  } catch { return []; }
}

/** Video mẫu → video mới do Muse tạo, cùng nhịp và động tác, nhân vật mới (PLAN-285). */
export function StudioRemake() {
  const options = useQuery({ queryKey: ["dung", "muse-lua-chon"], queryFn: () => studioGet<Options>("/remake/options"), staleTime: 300_000 });
  const setup = useSetup();
  const [from, setFrom] = useState("link");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [character, setCharacter] = useState("");
  const [outfit, setOutfit] = useState("");
  const [setting, setSetting] = useState("");
  const [audio, setAudio] = useState(true);
  const [channel, setChannel] = useState("manual");
  const [sent, setSent] = useState<number[]>(sentBefore);
  const keep = (ids: number[]) => { setSent(ids); try { localStorage.setItem(KEY, JSON.stringify(ids)); } catch { /* không lưu được thì thôi */ } };
  const first = options.data;
  useEffect(() => { if (first) { setCharacter((c) => c || first.characters[0].value); setOutfit((o) => o || first.outfits[0].value); } }, [first]);

  const run = useDo(() => {
    const form = new FormData();
    if (from === "link") form.append("url", url.trim()); else if (file) form.append("file", file);
    form.append("character", character);
    form.append("outfit", outfit);
    form.append("setting", setting.trim());
    form.append("keep_audio", String(audio));
    if (channel !== "manual") form.append("channel_id", channel);
    return studioForm<{ task_id: number }>("/remake", form).then((r) => { keep([r.task_id, ...sent].slice(0, 20)); setUrl(""); setFile(null); });
  }, "Đã nhận. Xong bot gửi video vào Telegram.");
  const ready = from === "link" ? !!url.trim() : !!file;

  return (
    <Page title="Tạo lại bằng Muse" about="Đưa một video mẫu, Muse tạo video mới cùng nhịp và động tác với nhân vật khác.">
      <Card>
        <CardHead title="Video mẫu" hint={`Hợp nhất là 5 đến 15 giây. Dài hơn ${first?.max_sec ?? 30} giây thì chỉ làm phần đầu.`} />
        {options.isPending ? <Loading rows={3} /> : options.isError ? <Failed error={options.error} retry={() => options.refetch()} /> : (
          <form className="space-y-5 p-5" onSubmit={(e) => { e.preventDefault(); if (ready) run.mutate(); }}>
            <div className="flex flex-wrap items-end gap-3">
              <Segments label="Lấy video mẫu từ" value={from} onChange={setFrom} items={[{ value: "link", label: "Link video" }, { value: "file", label: "File trên máy" }]} />
              {from === "link"
                ? <Field label="Link video mẫu" hideLabel placeholder="Link TikTok, YouTube Shorts hoặc Facebook Reels" value={url} onChange={(e) => setUrl(e.target.value)} wrapClass="basis-full sm:min-w-72 sm:flex-1 sm:basis-0" />
                : <FilePick accept="video/*" label="Chọn video…" file={file} onFile={setFile} />}
            </div>
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <Pick label="Nhân vật" value={character} onChange={setCharacter} options={options.data.characters} />
              <Pick label="Trang phục" value={outfit} onChange={setOutfit} options={options.data.outfits} />
              <Field label="Bối cảnh" placeholder="Trống: giống video mẫu" maxLength={120} value={setting} onChange={(e) => setSetting(e.target.value)} />
              <Pick label="Đăng lên" value={channel} onChange={setChannel} options={channelOptions(setup.data?.channels ?? [])} />
            </div>
            <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
              <Tick checked={audio} onChange={setAudio}>Dùng nhạc của video mẫu</Tick>
              <Button type="submit" className="sm:ml-auto" busy={run.isPending} disabled={!ready || !character || !outfit}><Sparkles size={16} aria-hidden /> Tạo video</Button>
            </div>
            <p className="text-[13.5px] text-muted">Mỗi 5 giây mất khoảng 2 phút và tốn hạn mức tuần của Muse. Nhân vật do AI tạo mới, không lấy mặt người trong video mẫu.</p>
          </form>
        )}
      </Card>
      {sent.length ? <JobsPanel ids={sent} title="Video đang tạo" onHide={() => keep([])} /> : null}
    </Page>
  );
}
