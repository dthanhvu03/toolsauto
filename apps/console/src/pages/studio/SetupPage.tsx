import { useState } from "react";
import { studioSend, useAssets, useDo, useSetup, type Asset, type Channel, type Setup, type Template } from "@/lib/studio";
import { Page } from "@/shell/Page";
import { Area } from "@/ui/Area";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Field } from "@/ui/Field";
import { Pick } from "@/ui/Pick";
import { Empty, Failed, Loading } from "@/ui/States";
import { Toggle } from "@/ui/Toggle";
import { VoicePicker } from "./parts";

const FLAGS: { key: "active" | "take_reup" | "auto_approve" | "show_credit"; title: string; hint: string }[] = [
  { key: "active", title: "Dùng kênh này", hint: "Tắt thì phần dựng video bỏ qua kênh." },
  { key: "take_reup", title: "Nhận video từ nguồn", hint: "Video tải về cho kênh này đi qua phần dựng trước khi đăng." },
  { key: "auto_approve", title: "Tự duyệt", hint: "Dựng xong và có caption thì tự chuyển sang Buffer, không chờ anh duyệt." },
  { key: "show_credit", title: "Ghi nguồn", hint: "Hiện «Nguồn: @…» trên video lấy về." },
];
const SLOTS: { key: "logo_asset_id" | "intro_asset_id" | "outro_asset_id"; label: string; kind: Asset["kind"] }[] = [
  { key: "logo_asset_id", label: "Logo", kind: "image" }, { key: "intro_asset_id", label: "Đoạn mở đầu", kind: "video" }, { key: "outro_asset_id", label: "Đoạn kết", kind: "video" },
];

function ChannelCard({ c, templates, assets }: { c: Channel; templates: Template[]; assets: Asset[] }) {
  const save = useDo((body: Partial<Channel>) => studioSend(`/channels/${c.id}`, "PATCH", body), `Đã lưu ${c.name}.`);
  const id = (v: string) => (v === "-" ? null : Number(v));
  return (
    <Card>
      <CardHead title={c.name} hint="Đổi gì là lưu ngay." />
      <div className="space-y-5 p-5">
        <div className="grid gap-4 md:grid-cols-2">{FLAGS.map((x) => <Toggle key={x.key} title={x.title} checked={!!c[x.key]} disabled={save.isPending} onChange={(on) => save.mutate({ [x.key]: on })}>{x.hint}</Toggle>)}</div>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <Pick label="Mẫu dựng" value={c.template_id ? String(c.template_id) : "-"} disabled={save.isPending} onChange={(v) => save.mutate({ template_id: id(v) })} options={[{ value: "-", label: "Mẫu cơ bản" }, ...templates.map((t) => ({ value: String(t.id), label: t.name }))]} />
          {SLOTS.map((s) => <Pick key={s.key} label={s.label} value={c[s.key] ? String(c[s.key]) : "-"} disabled={save.isPending} onChange={(v) => save.mutate({ [s.key]: id(v) })} options={[{ value: "-", label: "Không dùng" }, ...assets.filter((a) => a.kind === s.kind).map((a) => ({ value: String(a.id), label: a.title || `#${a.id}` }))]} />)}
        </div>
        <VoicePicker value={c.dub_voice} disabled={save.isPending} onChange={(v) => save.mutate({ dub_voice: v })} />
      </div>
    </Card>
  );
}

function TemplateCard({ t, kinds }: { t?: Template; kinds: Setup["template_kinds"] }) {
  const defaults = (k: string) => JSON.stringify(kinds.find((x) => x.kind === k)?.defaults ?? {}, null, 2);
  const first = t?.kind ?? kinds[0]?.kind ?? "basic";
  const [name, setName] = useState(t?.name ?? "");
  const [kind, setKind] = useState(first);
  const [params, setParams] = useState(t ? JSON.stringify(t.params, null, 2) : defaults(first));
  const save = useDo(() => studioSend(t ? `/templates/${t.id}` : "/templates", t ? "PUT" : "POST", { name: name.trim(), kind, params: JSON.parse(params || "{}") }), t ? "Đã lưu mẫu." : "Đã tạo mẫu.");
  let bad = "";
  try { JSON.parse(params || "{}"); } catch { bad = "Thông số chưa đúng dạng JSON nên chưa lưu được."; }
  return (
    <Card>
      <CardHead title={t ? t.name : "Tạo mẫu mới"} />
      <div className="space-y-3 p-5">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Tên mẫu" value={name} onChange={(e) => setName(e.target.value)} />
          <Pick label="Kiểu dựng" value={kind} onChange={(v) => { setKind(v); if (!t) setParams(defaults(v)); }} options={kinds.map((k) => ({ value: k.kind, label: k.kind }))} />
        </div>
        <Area label="Thông số (JSON)" mono className="min-h-36" value={params} onChange={(e) => setParams(e.target.value)} aria-invalid={!!bad} />
        {bad ? <p className="text-[13.5px] font-bold text-danger" role="alert">{bad}</p> : null}
        <Button busy={save.isPending} disabled={!name.trim() || !!bad} onClick={() => save.mutate()}>{t ? "Lưu mẫu" : "Tạo mẫu"}</Button>
      </div>
    </Card>
  );
}

export function StudioSetup() {
  const q = useSetup();
  const assets = useAssets();
  const [pick, setPick] = useState("");
  const add = useDo((id: string) => studioSend("/channels", "POST", { buffer_channel_id: id }).then(() => setPick("")), "Đã thêm kênh.");
  const d = q.data;
  return (
    <Page title="Kênh & mẫu dựng" about="Kênh Buffer nào đi qua phần dựng video, dùng mẫu nào, logo và giọng đọc gì.">
      {q.isPending ? <Card><Loading rows={6} /></Card> : q.isError || !d ? <Card><Failed error={q.error} retry={() => q.refetch()} /></Card> : (<>
        <Card>
          <CardHead title={`Kênh đang dùng (${d.channels.length})`} hint="Chỉ kênh có ở đây mới chọn được khi đưa video vào dựng." />
          {d.buffer_channels.length ? (
            <div className="flex flex-wrap items-end gap-3 p-5">
              <Pick label="Thêm kênh Buffer" className="w-full sm:w-80" value={pick} onChange={setPick} placeholder="Chọn kênh" options={d.buffer_channels.map((b) => ({ value: b.id, label: b.name }))} />
              <Button busy={add.isPending} disabled={!pick} onClick={() => add.mutate(pick)}>Thêm kênh</Button>
            </div>
          ) : <p className="px-5 py-4 text-[14px] text-muted">Không còn kênh Buffer nào để thêm.</p>}
          {d.channels.length === 0 ? <Empty title="Chưa có kênh nào trong phần dựng">Không có kênh thì vẫn dựng được, chọn «Đăng tay» khi đưa video vào.</Empty> : null}
        </Card>
        {d.channels.map((c) => <ChannelCard key={c.id} c={c} templates={d.templates} assets={assets.data?.assets ?? []} />)}
        <h2 className="pt-2 text-[20px] font-extrabold">Mẫu dựng</h2>
        <div className="grid items-start gap-5 xl:grid-cols-2">
          {d.templates.map((t) => <TemplateCard key={t.id} t={t} kinds={d.template_kinds} />)}
          <TemplateCard key={`moi-${d.templates.length}`} kinds={d.template_kinds} />
        </div>
      </>)}
    </Page>
  );
}
