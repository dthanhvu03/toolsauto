import { useMemo, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Switch } from "@ark-ui/react/switch";
import { Plus, RefreshCw, Trash2 } from "lucide-react";
import { get, send, type Ok } from "@/lib/api";
import { ago, num } from "@/lib/time";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead, FoldCard } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Field } from "@/ui/Field";
import { Pick, type Option } from "@/ui/Pick";
import { Empty, Failed, Loading } from "@/ui/States";
import { say } from "@/ui/toast";

type Source = {
  id: number;
  platform: string;
  url: string;
  handle?: string | null;
  min_views?: number | null;
  target_pages: string[];
  enabled: boolean;
  last_scanned_at?: number | null;
  last_found?: number | null;
  last_error?: string | null;
};
type Channel = { id: string; name: string; slots: string };
type Data = { items: Source[]; total: number; pages: Channel[] };

const KEY = ["sources"];

function useAct() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (run: () => Promise<Ok>) => run(),
    onSuccess: (r) => {
      (r.ok === false ? say.fail(new Error(r.message)) : say.ok(r.message || "Đã xong."));
      qc.invalidateQueries({ queryKey: KEY });
    },
    onError: say.fail,
  });
}

function AddSource({ channels }: { channels: Option[] }) {
  const [url, setUrl] = useState("");
  const [page, setPage] = useState("");
  const act = useAct();

  function submit(e: FormEvent) {
    e.preventDefault();
    const link = url.trim();
    if (!link) return;
    act.mutate(() => send("/api/admin/viral-sources", "POST", { url: link, target_page: page || undefined }), { onSuccess: () => setUrl("") });
  }

  return (
    <FoldCard title="Thêm nguồn" hint="Dán link kênh, chọn kênh sẽ đăng lại. Tool tự quét video mới của nguồn này về kho.">
      <form onSubmit={submit} className="grid gap-3 p-5 md:grid-cols-[1fr_260px_auto] md:items-end">
        <Field label="Link kênh nguồn" placeholder="https://www.tiktok.com/@tenkenh" value={url} onChange={(e) => setUrl(e.target.value)} inputMode="url" autoComplete="off" required />
        <Pick label="Đăng lên kênh" options={channels} value={page} onChange={setPage} placeholder="Chọn kênh đăng" />
        <Button type="submit" busy={act.isPending}>
          <Plus size={18} aria-hidden /> Thêm nguồn
        </Button>
      </form>
    </FoldCard>
  );
}

function Row({ src, channels, onDelete }: { src: Source; channels: Option[]; onDelete: (s: Source) => void }) {
  const act = useAct();
  // Nguồn cũ có thể gắn nhiều kênh; ô chọn chỉ đổi khi anh chủ động chọn, không tự ghi đè.
  const many = src.target_pages.length > 1;
  const names = src.target_pages.map((id) => channels.find((c) => c.value === id)?.label ?? id);

  return (
    <li className="grid gap-3 border-t border-line px-5 py-4 first:border-t-0 lg:grid-cols-[minmax(0,1fr)_240px_auto] lg:items-center">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <a href={src.url} target="_blank" rel="noreferrer" className="truncate text-[16px] font-extrabold hover:text-leaf">
            {src.handle ? `@${src.handle.replace(/^@/, "")}` : src.url}
          </a>
          <Badge tone="water">{src.platform}</Badge>
          {!src.enabled ? <Badge>Đang tắt</Badge> : null}
        </div>
        <p className="mt-1 text-[13.5px] text-muted">
          Quét lần cuối {ago(src.last_scanned_at)}
          {src.last_found != null ? ` · lấy được ${num(src.last_found)} video` : ""}
          {src.min_views ? ` · chỉ lấy video từ ${num(src.min_views)} lượt xem` : ""}
        </p>
        {src.last_error ? <p className="mt-1 text-[13.5px] font-semibold text-danger wrap-anywhere">Lần quét gần nhất lỗi: {src.last_error}</p> : null}
        {many ? <p className="mt-1 text-[13.5px] text-muted">Đang đăng lên {names.length} kênh: {names.join(", ")}. Chọn ở ô bên sẽ đổi thành một kênh.</p> : null}
      </div>

      <Pick
        label={`Kênh đăng của nguồn ${src.handle ?? src.url}`}
        hideLabel
        options={channels}
        value={many ? "" : (src.target_pages[0] ?? "")}
        placeholder={many ? `${names.length} kênh` : "Chưa chọn kênh"}
        disabled={act.isPending}
        onChange={(v) => v && act.mutate(() => send(`/api/admin/viral-sources/${src.id}/page`, "POST", { target_page: v }))}
      />

      <div className="flex flex-wrap items-center gap-2">
        <Switch.Root
          checked={src.enabled}
          disabled={act.isPending}
          onCheckedChange={() => act.mutate(() => send(`/api/admin/viral-sources/${src.id}/toggle`, "POST"))}
          className="flex min-h-11 cursor-pointer items-center gap-2 pr-1"
        >
          <Switch.Control className="flex h-7 w-12 items-center rounded-full bg-[#b9d3c6] p-0.5 transition-colors data-[state=checked]:bg-leaf">
            <Switch.Thumb className="h-6 w-6 rounded-full bg-white shadow transition-transform data-[state=checked]:translate-x-5" />
          </Switch.Control>
          <Switch.Label className="w-12 text-[14px] font-bold">{src.enabled ? "Bật" : "Tắt"}</Switch.Label>
          <Switch.HiddenInput />
        </Switch.Root>
        <Button tone="soft" size="sm" busy={act.isPending} onClick={() => act.mutate(() => send(`/api/admin/viral-sources/${src.id}/scan`, "POST"))}>
          <RefreshCw size={15} aria-hidden /> Quét ngay
        </Button>
        <Button tone="ghost" size="sm" onClick={() => onDelete(src)} aria-label={`Xoá nguồn ${src.handle ?? src.url}`}>
          <Trash2 size={16} aria-hidden />
        </Button>
      </div>
    </li>
  );
}

export function Sources() {
  const q = useQuery({ queryKey: KEY, queryFn: () => get<Data>("/api/admin/viral-sources") });
  const [doomed, setDoomed] = useState<Source | null>(null);
  const del = useAct();
  const channels = useMemo<Option[]>(() => (q.data?.pages ?? []).map((p) => ({ value: p.id, label: p.name, hint: p.slots ? `Giờ đăng: ${p.slots}` : undefined })), [q.data]);
  const on = q.data?.items.filter((s) => s.enabled).length ?? 0;

  return (
    <Page title="Nguồn video" about="Các kênh mà tool tự quét video về. Mỗi nguồn gắn với một kênh sẽ đăng lại. Tắt nguồn thì video chưa đăng của nguồn đó cũng dừng, bật lại thì chạy tiếp.">
      <AddSource channels={channels} />
      <Card>
        <CardHead title="Nguồn đang theo dõi" hint={q.data ? `${num(on)} nguồn đang bật trong ${num(q.data.total)} nguồn.` : undefined} />
        {q.isPending ? (
          <Loading />
        ) : q.isError ? (
          <Failed error={q.error} retry={() => q.refetch()} />
        ) : q.data.items.length === 0 ? (
          <Empty title="Chưa có nguồn nào">Dán link kênh đầu tiên ở ô phía trên.</Empty>
        ) : (
          <ul>
            {q.data.items.map((s) => (
              <Row key={s.id} src={s} channels={channels} onDelete={setDoomed} />
            ))}
          </ul>
        )}
      </Card>

      <Confirm
        open={doomed !== null}
        onClose={() => setDoomed(null)}
        title="Xoá nguồn này?"
        action="Xoá nguồn"
        busy={del.isPending}
        onConfirm={() => doomed && del.mutate(() => send(`/api/admin/viral-sources/${doomed.id}`, "DELETE"), { onSettled: () => setDoomed(null) })}
      >
        Tool sẽ thôi quét <b>{doomed?.handle ?? doomed?.url}</b>. Video đã lấy về vẫn nằm trong kho. Nếu chỉ muốn tạm ngưng, gạt công tắc sang «Tắt».
      </Confirm>
    </Page>
  );
}
