import { useMemo, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Editable } from "@ark-ui/react/editable";
import { Check, CircleAlert, Pencil, RefreshCw, Save, TriangleAlert, X } from "lucide-react";
import { get, send, type Ok } from "@/lib/api";
import { ago, num } from "@/lib/time";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Field } from "@/ui/Field";
import { Pick, type Option } from "@/ui/Pick";
import { Empty, Failed, Loading } from "@/ui/States";
import { say } from "@/ui/toast";

type Notice = { level: "error" | "warn"; text: string };
type Health = { notices: Notice[]; checked_at: number | null; quota: { limit: number; remaining: number } | null };
type Account = { slot: number; label: string; mask: string; enabled: boolean; channels: { id?: string; name: string; service?: string }[]; health?: Health | null };
type Unsupported = { id: string; name: string; service: string; slot: number };
type Keys = { accounts: Account[]; unsupported?: Unsupported[] };
type Pref = { id: string; name: string; hours: string; default_hours: string; custom_hours: boolean; language: string; custom_language: boolean; link: string };
type Prefs = { channels: Pref[]; languages: { code: string; label: string }[]; link_modes: { code: string; label: string }[]; links_on: boolean };

const KEYS = ["buffer-keys"];
const PREFS = ["buffer-prefs"];

/** Chạy một lệnh ghi, báo kết quả, rồi tải lại các danh sách liên quan (cả trang Nguồn video vì giờ đăng hiện ở đó). */
function useAct() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (run: () => Promise<Ok>) => run(),
    onSuccess: (r) => {
      (r.ok === false ? say.fail(new Error(r.message)) : say.ok(r.message || "Đã lưu."));
      for (const key of [KEYS, PREFS, ["sources"]]) qc.invalidateQueries({ queryKey: key });
    },
    onError: say.fail,
  });
}

function AccountRow({ a }: { a: Account }) {
  const act = useAct();
  const errors = a.health?.notices.filter((n) => n.level === "error") ?? [];
  const warns = a.health?.notices.filter((n) => n.level === "warn") ?? [];

  return (
    <li className="border-t border-line px-5 py-4 first:border-t-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Editable.Root
          defaultValue={a.label}
          key={a.label}
          submitMode="enter"
          activationMode="none"
          disabled={act.isPending}
          onValueCommit={(d) => {
            const label = d.value.trim();
            if (label && label !== a.label) act.mutate(() => send(`/api/buffer/keys/${a.slot}`, "PATCH", { label }));
          }}
          className="flex min-w-0 items-center gap-1.5"
        >
          <Editable.Label className="sr-only">Tên tài khoản ở vị trí {a.slot}</Editable.Label>
          <Editable.Area className="min-w-0">
            <Editable.Input className="min-h-10 w-56 rounded-lg border border-leaf bg-paper px-2.5 text-[16px] font-bold" />
            <Editable.Preview className="truncate text-[16.5px] font-extrabold" />
          </Editable.Area>
          <Editable.Context>
            {(api) =>
              api.editing ? (
                <>
                  <Editable.SubmitTrigger className="grid h-9 w-9 place-items-center rounded-lg text-leaf hover:bg-leaf-soft" aria-label="Lưu tên">
                    <Check size={17} aria-hidden />
                  </Editable.SubmitTrigger>
                  <Editable.CancelTrigger className="grid h-9 w-9 place-items-center rounded-lg text-muted hover:bg-soft" aria-label="Thôi không đổi tên">
                    <X size={17} aria-hidden />
                  </Editable.CancelTrigger>
                </>
              ) : (
                <Editable.EditTrigger className="grid h-9 w-9 place-items-center rounded-lg text-muted hover:bg-soft" aria-label={`Đổi tên ${a.label}`}>
                  <Pencil size={15} aria-hidden />
                </Editable.EditTrigger>
              )
            }
          </Editable.Context>
        </Editable.Root>

        <span className="font-mono text-[13.5px] text-muted">{a.mask}</span>
        {!a.enabled ? (
          <Badge>Đang tắt</Badge>
        ) : errors.length ? (
          <Badge tone="danger">Có lỗi</Badge>
        ) : warns.length ? (
          <Badge tone="warn">Cần để ý</Badge>
        ) : a.health?.checked_at ? (
          <Badge tone="leaf">Đang chạy tốt</Badge>
        ) : (
          <Badge>Chưa kiểm tra</Badge>
        )}
      </div>

      <p className="mt-1.5 text-[14px] text-muted">
        Vị trí {a.slot}
        {a.health?.quota ? ` · còn ${num(a.health.quota.remaining)} / ${num(a.health.quota.limit)} lượt gọi Buffer` : ""}
        {a.health?.checked_at ? ` · Buffer trả lời ${ago(a.health.checked_at)}` : ""}
      </p>

      {a.channels.length ? (
        <ul className="mt-2.5 flex flex-wrap gap-1.5">
          {a.channels.map((c) => (
            <li key={c.id ?? c.name}>
              <Badge tone="water">
                {c.name}
                {c.service ? <span className="font-semibold opacity-75">· {c.service}</span> : null}
              </Badge>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-[14px] text-muted">Key này chưa nối kênh nào trên Buffer.</p>
      )}

      {[...errors, ...warns].map((n, i) => (
        <p key={i} className={`mt-2.5 flex items-start gap-2 rounded-xl px-3 py-2 text-[14px] font-semibold ${n.level === "error" ? "bg-danger-soft text-danger" : "bg-warn-soft text-warn"}`}>
          {n.level === "error" ? <CircleAlert size={17} className="mt-0.5 shrink-0" aria-hidden /> : <TriangleAlert size={17} className="mt-0.5 shrink-0" aria-hidden />}
          <span className="min-w-0 wrap-anywhere">{n.text}</span>
        </p>
      ))}
    </li>
  );
}

const NEW = "new";

function KeyForm({ accounts }: { accounts: Account[] }) {
  const [target, setTarget] = useState(NEW);
  const [label, setLabel] = useState("");
  const [secret, setSecret] = useState("");
  const act = useAct();
  const options = useMemo<Option[]>(
    () => [{ value: NEW, label: "Thêm tài khoản Buffer mới" }, ...accounts.map((a) => ({ value: String(a.slot), label: `Thay key của ${a.label}`, hint: `Vị trí ${a.slot} · ${a.mask}` }))],
    [accounts],
  );

  function submit(e: FormEvent) {
    e.preventDefault();
    const key = secret.trim();
    if (!key) return;
    const body = target === NEW ? { label: label.trim(), secret: key } : { slot: Number(target), secret: key };
    act.mutate(() => send("/api/buffer/keys", "POST", body), {
      onSuccess: (r) => {
        if (r.ok === false) return;
        setSecret("");
        setLabel("");
      },
    });
  }

  return (
    <Card>
      <CardHead title="Thêm hoặc thay key" hint="Lấy key ở Buffer → Settings → API. Lưu xong tool tự quét kênh của key đó. Key đã lưu chỉ hiện dạng che." />
      <form onSubmit={submit} className="grid gap-3 p-5 lg:grid-cols-[260px_1fr_1fr_auto] lg:items-end">
        <Pick label="Việc cần làm" options={options} value={target} onChange={(v) => setTarget(v || NEW)} />
        {target === NEW ? <Field label="Tên để anh nhận ra" placeholder="Ví dụ: Hoa Lệ Đây" value={label} onChange={(e) => setLabel(e.target.value)} autoComplete="off" required /> : null}
        <Field label="Key Buffer" type="password" placeholder="Dán key vào đây" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" required wrapClass={target === NEW ? undefined : "lg:col-span-2"} />
        <Button type="submit" busy={act.isPending}>
          <Save size={17} aria-hidden /> {target === NEW ? "Thêm key" : "Thay key"}
        </Button>
      </form>
    </Card>
  );
}

function PrefRow({ p, languages, linkModes, linksOn }: { p: Pref; languages: Option[]; linkModes: Option[]; linksOn: boolean }) {
  const [hours, setHours] = useState(p.hours);
  const [language, setLanguage] = useState(p.language);
  const [link, setLink] = useState(p.link);
  const act = useAct();
  const dirty = hours.trim() !== p.hours || language !== p.language || link !== p.link;

  function submit(e: FormEvent) {
    e.preventDefault();
    act.mutate(() => send(`/api/buffer/channels/${encodeURIComponent(p.id)}/prefs`, "PUT", { hours, language, link }), {
      onSuccess: (r) => {
        const saved = (r as Ok & { channel?: Pref }).channel;
        if (saved) setHours(saved.hours);
      },
    });
  }

  return (
    <li className="border-t border-line px-5 py-4 first:border-t-0">
      <form onSubmit={submit} className="grid gap-3 lg:grid-cols-[200px_minmax(0,1fr)_190px_170px_auto] lg:items-end">
        <div className="min-w-0 lg:pb-2.5">
          <p className="truncate text-[16px] font-extrabold">{p.name}</p>
          <p className="text-[13px] text-muted">{p.custom_hours ? "Giờ anh tự đặt" : "Đang dùng giờ mặc định"}</p>
        </div>
        <div className="min-w-0">
          <Field label={`Giờ đăng mỗi ngày của ${p.name}`} hideLabel value={hours} onChange={(e) => setHours(e.target.value)} placeholder={p.default_hours || "07:00, 11:45, 18:30"} inputMode="text" autoComplete="off" />
          <p className="mt-1 text-[13px] text-muted">
            Để trống là về {p.default_hours || "giờ mặc định"}.
          </p>
        </div>
        <div className="lg:pb-[22px]">
          <Pick label={`Ngôn ngữ caption của ${p.name}`} hideLabel options={languages} value={language} onChange={(v) => v && setLanguage(v)} />
        </div>
        <div className="lg:pb-[22px]">
          <Pick label={`Cách dẫn tới món của ${p.name}`} hideLabel options={linkModes} value={link} onChange={(v) => v && setLink(v)} disabled={!linksOn} />
        </div>
        <div className="lg:pb-[22px]">
          <Button type="submit" tone={dirty ? "leaf" : "soft"} disabled={!dirty} busy={act.isPending}>
            Lưu
          </Button>
        </div>
      </form>
    </li>
  );
}

export function BufferKeys() {
  const keys = useQuery({ queryKey: KEYS, queryFn: () => get<Keys>("/api/buffer/keys") });
  const prefs = useQuery({ queryKey: PREFS, queryFn: () => get<Prefs>("/api/buffer/channels/prefs") });
  const check = useAct();
  const languages = useMemo<Option[]>(() => (prefs.data?.languages ?? []).map((l) => ({ value: l.code, label: `Caption ${l.label}` })), [prefs.data]);
  const linkModes = useMemo<Option[]>(() => (prefs.data?.link_modes ?? []).map((m) => ({ value: m.code, label: m.label })), [prefs.data]);
  const accounts = keys.data?.accounts ?? [];
  const unsupported = keys.data?.unsupported ?? [];
  const broken = accounts.filter((a) => a.health?.notices.some((n) => n.level === "error")).length;

  return (
    <Page title="Kênh & key Buffer" about="Key của từng tài khoản Buffer, cùng giờ đăng, ngôn ngữ caption và link món của từng kênh.">
      <Card>
        <CardHead
          title="Tài khoản Buffer"
          hint={keys.data ? (broken ? `${broken} tài khoản đang có lỗi cần xử lý.` : `${accounts.length} tài khoản, không có lỗi nào.`) : undefined}
          action={
            <Button tone="soft" size="sm" busy={check.isPending} onClick={() => check.mutate(() => send("/api/buffer/keys/check", "POST"))}>
              <RefreshCw size={15} aria-hidden /> Hỏi Buffer ngay
            </Button>
          }
        />
        {keys.isPending ? (
          <Loading rows={3} />
        ) : keys.isError ? (
          <Failed error={keys.error} retry={() => keys.refetch()} />
        ) : accounts.length === 0 ? (
          <Empty title="Chưa có key Buffer nào">Thêm key đầu tiên ở ô phía dưới để tool biết đăng lên đâu.</Empty>
        ) : (
          <ul>
            {accounts.map((a) => (
              <AccountRow key={a.slot} a={a} />
            ))}
          </ul>
        )}
        {unsupported.length ? (
          <p className="flex items-start gap-2 border-t border-line bg-warn-soft px-5 py-3 text-[14px] text-warn">
            <TriangleAlert size={17} className="mt-0.5 shrink-0" aria-hidden />
            <span>
              Tool chưa đăng được lên: <b>{unsupported.map((c) => `${c.name} (${c.service})`).join(", ")}</b>. Các kênh này không hiện ở ô chọn kênh đăng.
            </span>
          </p>
        ) : null}
      </Card>

      <KeyForm accounts={accounts} />

      <Card>
        <CardHead title="Cài đặt từng kênh" hint={`Giờ đăng (cách nhau bằng dấu phẩy), ngôn ngữ và cách dẫn tới món (TikTok không bấm được link nên ghi mã). Bài đã hẹn giữ nguyên.${prefs.data && !prefs.data.links_on ? " Gắn món đang tắt chung ở Cài đặt." : ""}`} />
        {prefs.isPending ? (
          <Loading rows={5} />
        ) : prefs.isError ? (
          <Failed error={prefs.error} retry={() => prefs.refetch()} />
        ) : prefs.data.channels.length === 0 ? (
          <Empty title="Chưa có kênh nào">Kênh hiện ở đây sau khi anh thêm key Buffer.</Empty>
        ) : (
          <ul>
            {prefs.data.channels.map((p) => (
              <PrefRow key={`${p.id}:${p.hours}:${p.language}:${p.link}`} p={p} languages={languages} linkModes={linkModes} linksOn={prefs.data.links_on} />
            ))}
          </ul>
        )}
      </Card>

    </Page>
  );
}
