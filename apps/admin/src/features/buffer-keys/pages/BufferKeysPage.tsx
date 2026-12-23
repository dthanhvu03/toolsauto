import { useState, type FormEvent } from "react";
import { Check, CircleAlert, CircleCheck, Pencil, RefreshCw, TriangleAlert, X } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { cn } from "@/shared/lib/cn";
import { PageHeader } from "@/shared/ui/PageHeader";
import { Panel } from "@/shared/ui/Panel";
import { QueryBody } from "@/shared/ui/QueryBody";
import { inputClass, primaryBtnClass, selectClass } from "@/shared/ui/controls";
import { ChannelPrefs } from "../components/ChannelPrefs";
import { checkBufferKeys, fetchBufferKeys, renameBufferKey, saveBufferKey, type BufferAccount } from "../api/bufferKeysApi";

/** Sổ key Buffer: thêm key mới (slot kế tiếp) hoặc đổi key của một tài khoản (giữ số slot). */
export function BufferKeysPage() {
  const qc = useQueryClient();
  const keys = useQuery({ queryKey: ["buffer-keys"], queryFn: fetchBufferKeys, refetchInterval: 5 * 60_000 });
  const accounts = keys.data?.accounts ?? [];
  const unsupported = keys.data?.unsupported ?? [];

  const [slot, setSlot] = useState("");
  const [label, setLabel] = useState("");
  const [secret, setSecret] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const fresh = slot === "";
  const [editing, setEditing] = useState<number | null>(null);

  const rename = useMutation({
    mutationFn: (v: { slot: number; label: string }) => renameBufferKey(v.slot, v.label),
    onSuccess: (r) => {
      setMsg({ ok: true, text: r.message });
      setEditing(null);
      qc.invalidateQueries({ queryKey: ["buffer-keys"] });
    },
    onError: (e: Error) => setMsg({ ok: false, text: e.message }),
  });
  const nameCell = (a: BufferAccount) => (
    <AccountName
      account={a}
      editing={editing === a.slot}
      busy={rename.isPending}
      onEdit={() => setEditing(a.slot)}
      onCancel={() => setEditing(null)}
      onSave={(label) => (label === a.label ? setEditing(null) : rename.mutate({ slot: a.slot, label }))}
    />
  );

  const save = useMutation({
    mutationFn: () => saveBufferKey(fresh ? { label, secret } : { slot: Number(slot), secret }),
    onSuccess: (r) => {
      setMsg({ ok: true, text: r.message });
      setSecret("");
      setLabel("");
      setSlot("");
      qc.invalidateQueries({ queryKey: ["buffer-keys"] });
    },
    onError: (e: Error) => setMsg({ ok: false, text: e.message }),
  });

  const [checkMsg, setCheckMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const check = useMutation({
    mutationFn: checkBufferKeys,
    onSuccess: (r) => {
      setCheckMsg({ ok: true, text: r.message });
      qc.invalidateQueries({ queryKey: ["buffer-keys"] });
      qc.invalidateQueries({ queryKey: ["buffer-alerts"] });
    },
    onError: (e: Error) => setCheckMsg({ ok: false, text: e.message }),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!secret.trim() || (fresh && !label.trim())) return;
    setMsg(null);
    save.mutate();
  };

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader title="Kênh & key Buffer" subtitle="Key của từng tài khoản Buffer, và khung giờ đăng + ngôn ngữ caption của từng kênh." />

      {accounts.some((a) => a.health) ? (
        <Panel className="mt-4">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-slate-100 px-4 py-3">
            <h2 className="text-sm font-semibold text-slate-800">Thông báo</h2>
            {checkMsg ? (
              <span className={cn("text-xs", checkMsg.ok ? "text-slate-500" : "text-red-700")}>{checkMsg.text}</span>
            ) : null}
            <button
              type="button"
              onClick={() => check.mutate()}
              disabled={check.isPending}
              className="ml-auto inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-slate-200 px-3 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
            >
              <RefreshCw className={cn("size-4", check.isPending && "animate-spin")} />
              {check.isPending ? "Đang hỏi Buffer…" : "Kiểm tra lại"}
            </button>
          </div>
          <ul className="divide-y divide-slate-100">
            {accounts.map((a) => (a.health ? <HealthRow key={a.slot} account={a} /> : null))}
          </ul>
        </Panel>
      ) : null}

      <Panel className="mt-4 p-4">
        <form onSubmit={submit} className="flex flex-col gap-3 md:flex-row md:flex-wrap md:items-end">
          <label className="flex flex-col gap-1 text-xs text-slate-500 md:w-56">
            Tài khoản
            <select className={selectClass} value={slot} onChange={(e) => setSlot(e.target.value)}>
              <option value="">Key mới</option>
              {accounts.map((a) => (
                <option key={a.slot} value={a.slot}>
                  Slot {a.slot} · {a.label}
                </option>
              ))}
            </select>
          </label>
          {fresh ? (
            <label className="flex min-w-0 grow flex-col gap-1 text-xs text-slate-500 md:min-w-[12rem]">
              Tên tài khoản
              <input
                className={inputClass}
                value={label}
                onChange={(e) => setLabel(e.target.value)}
                placeholder="Tên anh nhận ra, ví dụ Hoa Lệ Đây"
                autoComplete="off"
                required
              />
            </label>
          ) : null}
          <label className="flex min-w-0 grow flex-col gap-1 text-xs text-slate-500 md:min-w-[14rem]">
            Key API
            <input
              className={inputClass}
              type="password"
              value={secret}
              onChange={(e) => setSecret(e.target.value)}
              placeholder="Dán key Buffer"
              autoComplete="new-password"
              required
            />
          </label>
          <button type="submit" className={primaryBtnClass} disabled={save.isPending}>
            {save.isPending ? "Đang lưu…" : fresh ? "Thêm key" : "Đổi key"}
          </button>
        </form>
        <p className="mt-2 text-xs text-slate-400">
          Key mới vào slot kế tiếp. Chọn tài khoản có sẵn thì chỉ thay key của slot đó.
        </p>
        {msg ? (
          <p className={cn("mt-2 text-sm", msg.ok ? "text-emerald-700" : "text-red-700")}>{msg.text}</p>
        ) : null}
      </Panel>

      {unsupported.length ? (
        <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <b>Chưa đăng được lên:</b>{" "}
          {unsupported.map((c) => `${c.name} (${c.service}, slot ${c.slot})`).join(", ")}. Hệ thống mới đăng được
          Facebook, TikTok, Instagram, YouTube nên kênh này chưa có ở trang Nguồn video.
        </div>
      ) : null}

      <Panel className="mt-4">
        <QueryBody isLoading={keys.isLoading} isError={keys.isError} loadingText="Đang tải…" errorText="Lỗi tải sổ key">
          {accounts.length === 0 ? (
            <p className="p-6 text-center text-sm text-slate-500">Chưa có key. Điền tên và key rồi bấm Thêm key.</p>
          ) : (
            <>
              <ul className="divide-y divide-slate-100 md:hidden">
                {accounts.map((a) => (
                  <li key={a.slot} className={cn("px-4 py-3", !a.enabled && "opacity-60")}>
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-800">
                      <span className="font-mono text-xs text-slate-400">#{a.slot}</span>
                      {nameCell(a)}
                      <span className="ml-auto font-mono text-xs font-normal text-slate-500">{a.mask}</span>
                    </div>
                    <Channels account={a} />
                  </li>
                ))}
              </ul>
              <div className="hidden overflow-x-auto md:block">
                <table className="w-full text-sm">
                  <thead className="bg-slate-50 text-left text-xs text-slate-500">
                    <tr>
                      <th className="w-16 px-4 py-2 font-medium">Slot</th>
                      <th className="px-4 py-2 font-medium">Tài khoản</th>
                      <th className="px-4 py-2 font-medium">Key</th>
                      <th className="px-4 py-2 font-medium">Kênh của key này</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {accounts.map((a) => (
                      <tr key={a.slot} className={cn(!a.enabled && "opacity-60")}>
                        <td className="px-4 py-2 font-mono text-slate-500">{a.slot}</td>
                        <td className="px-4 py-2 font-medium text-slate-800">
                          <div className="flex items-center gap-2">
                            {nameCell(a)}
                            {!a.enabled ? <span className="text-xs font-normal text-slate-400">(tắt)</span> : null}
                          </div>
                        </td>
                        <td className="px-4 py-2 font-mono text-xs text-slate-600">{a.mask}</td>
                        <td className="px-4 py-2">
                          <Channels account={a} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </QueryBody>
      </Panel>

      <ChannelPrefs />
    </div>
  );
}

const clock = new Intl.DateTimeFormat("vi-VN", {
  timeZone: "Asia/Ho_Chi_Minh",
  hour: "2-digit",
  minute: "2-digit",
  day: "2-digit",
  month: "2-digit",
});

/** Một key: các thông báo cần xử lý, hoặc dòng «ổn»; kèm lượt gọi còn lại và giờ kiểm tra. */
function HealthRow({ account }: { account: BufferAccount }) {
  const health = account.health!;
  const facts = [
    health.quota ? `Còn ${health.quota.remaining}/${health.quota.limit} lượt gọi` : null,
    health.checked_at ? `Kiểm tra lúc ${clock.format(health.checked_at * 1000)}` : "Chưa kiểm tra lần nào",
  ].filter(Boolean);
  return (
    <li className="px-4 py-3 text-sm">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <span className="font-mono text-xs text-slate-400">#{account.slot}</span>
        <span className="font-medium text-slate-800">{account.label}</span>
        <span className="text-xs text-slate-500 sm:ml-auto">{facts.join(" · ")}</span>
      </div>
      <ul className="mt-1.5 flex flex-col gap-1.5">
        {health.notices.map((n) => (
          <li
            key={n.text}
            className={cn(
              "flex gap-2 rounded-lg px-3 py-2",
              n.level === "error" ? "bg-red-50 text-red-800" : "bg-amber-50 text-amber-900"
            )}
          >
            {n.level === "error" ? <CircleAlert className="mt-0.5 size-4 shrink-0" /> : <TriangleAlert className="mt-0.5 size-4 shrink-0" />}
            <span className="min-w-0 break-words">{n.text}</span>
          </li>
        ))}
        {!health.notices.length && health.checked_at ? (
          <li className="flex items-center gap-2 text-emerald-700">
            <CircleCheck className="size-4 shrink-0" /> Các trang đang kết nối, không có lỗi.
          </li>
        ) : null}
      </ul>
    </li>
  );
}

function Channels({ account }: { account: BufferAccount }) {
  if (!account.channels.length) return <p className="mt-1 text-xs text-slate-400 md:mt-0">Chưa quét kênh</p>;
  return (
    <div className="mt-1 flex flex-wrap gap-1 md:mt-0">
      {account.channels.map((c, i) => (
        <span key={c.id ?? i} className="rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
          {c.name}
          {c.service ? <span className="text-slate-400"> · {c.service}</span> : null}
        </span>
      ))}
    </div>
  );
}

/** Tên tài khoản — bấm bút chì để sửa tại chỗ (Enter lưu, Esc huỷ). */
function AccountName({
  account,
  editing,
  busy,
  onEdit,
  onCancel,
  onSave,
}: {
  account: BufferAccount;
  editing: boolean;
  busy: boolean;
  onEdit: () => void;
  onCancel: () => void;
  onSave: (label: string) => void;
}) {
  const [draft, setDraft] = useState(account.label);
  if (!editing) {
    return (
      <span className="group inline-flex min-w-0 items-center gap-1">
        <span className="truncate">{account.label}</span>
        <button
          type="button"
          onClick={() => {
            setDraft(account.label);
            onEdit();
          }}
          className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-indigo-600"
          title="Sửa tên"
          aria-label={`Sửa tên ${account.label}`}
        >
          <Pencil className="size-3.5" />
        </button>
      </span>
    );
  }
  const save = () => draft.trim() && onSave(draft.trim());
  return (
    <span className="inline-flex min-w-0 items-center gap-1">
      <input
        autoFocus
        className="h-8 min-w-0 w-48 rounded-md border border-indigo-300 px-2 text-sm font-normal"
        value={draft}
        maxLength={80}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") save();
          if (e.key === "Escape") onCancel();
        }}
        disabled={busy}
      />
      <button type="button" onClick={save} disabled={busy || !draft.trim()} className="rounded p-1 text-emerald-600 hover:bg-emerald-50 disabled:opacity-40" title="Lưu" aria-label="Lưu tên">
        <Check className="size-4" />
      </button>
      <button type="button" onClick={onCancel} disabled={busy} className="rounded p-1 text-slate-400 hover:bg-slate-100" title="Huỷ" aria-label="Huỷ">
        <X className="size-4" />
      </button>
    </span>
  );
}
