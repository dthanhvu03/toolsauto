import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { cn } from "@/shared/lib/cn";
import { Panel } from "@/shared/ui/Panel";
import { QueryBody } from "@/shared/ui/QueryBody";
import { ghostBtnClass, inputClass, primaryBtnClass, selectClass } from "@/shared/ui/controls";
import { fetchChannelPrefs, saveChannelPrefs, type ChannelPref, type ChannelPrefsData } from "../api/bufferKeysApi";

/** Mỗi kênh một dòng: khung giờ đăng trong ngày và ngôn ngữ caption. Lưu là áp dụng cho bài xếp từ lúc đó. */
export function ChannelPrefs() {
  const prefs = useQuery({ queryKey: ["buffer-channel-prefs"], queryFn: fetchChannelPrefs });
  const channels = prefs.data?.channels ?? [];
  return (
    <Panel className="mt-4">
      <div className="border-b border-slate-100 px-4 py-3">
        <h2 className="text-sm font-semibold text-slate-800">Cài đặt từng kênh</h2>
        <p className="mt-1 text-xs text-slate-500">
          Khung giờ đăng mỗi ngày (giờ Việt Nam, cách nhau bằng dấu phẩy) và ngôn ngữ AI viết caption. Mỗi khung giờ là
          một bài. Bài đã hẹn giữ nguyên giờ cũ; lịch trên Buffer không tự đổi theo.
        </p>
      </div>
      <QueryBody isLoading={prefs.isLoading} isError={prefs.isError} loadingText="Đang tải…" errorText="Lỗi tải cài đặt kênh">
        {channels.length === 0 ? (
          <p className="p-6 text-center text-sm text-slate-500">Chưa có kênh nào. Thêm key Buffer để quét kênh.</p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {channels.map((c) => (
              <ChannelRow key={c.id} channel={c} languages={prefs.data?.languages ?? []} />
            ))}
          </ul>
        )}
      </QueryBody>
    </Panel>
  );
}

function ChannelRow({ channel, languages }: { channel: ChannelPref; languages: ChannelPrefsData["languages"] }) {
  const qc = useQueryClient();
  const [hours, setHours] = useState(channel.hours);
  const [language, setLanguage] = useState(channel.language);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const dirty = hours.trim() !== channel.hours || language !== channel.language;

  const save = useMutation({
    mutationFn: (body: { hours: string; language: string }) => saveChannelPrefs(channel.id, body),
    onSuccess: (r) => {
      setHours(r.channel.hours);
      setLanguage(r.channel.language);
      setMsg({ ok: true, text: r.message });
      qc.invalidateQueries({ queryKey: ["buffer-channel-prefs"] });
      qc.invalidateQueries({ queryKey: ["admin-viral-sources"] });
    },
    onError: (e: Error) => setMsg({ ok: false, text: e.message }),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setMsg(null);
    save.mutate({ hours, language });
  };
  const count = hours.split(/[,;\s]+/).filter(Boolean).length;

  return (
    <li className="px-4 py-3">
      <form onSubmit={submit} className="flex flex-col gap-2 md:flex-row md:flex-wrap md:items-end md:gap-3">
        <div className="min-w-0 md:w-52">
          <p className="break-words text-sm font-semibold text-slate-800 [overflow-wrap:anywhere]">{channel.name}</p>
          <p className="text-xs text-slate-500">
            {count ? `${count} bài / ngày · ${count * 7} bài / tuần` : "Để trống: dùng giờ mặc định"}
          </p>
        </div>
        <label className="flex min-w-0 grow flex-col gap-1 text-xs text-slate-500 md:min-w-[16rem]">
          Khung giờ đăng
          <input
            className={cn(inputClass, "font-mono tabular-nums")}
            value={hours}
            onChange={(e) => setHours(e.target.value)}
            placeholder={channel.default_hours}
            inputMode="text"
            autoComplete="off"
            aria-label={`Khung giờ đăng của ${channel.name}`}
          />
        </label>
        <label className="flex flex-col gap-1 text-xs text-slate-500 md:w-40">
          Caption viết bằng
          <select
            className={selectClass}
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            aria-label={`Ngôn ngữ caption của ${channel.name}`}
          >
            {languages.map((l) => (
              <option key={l.code} value={l.code}>
                {l.label}
              </option>
            ))}
          </select>
        </label>
        <div className="flex gap-2">
          <button type="submit" className={primaryBtnClass} disabled={!dirty || save.isPending}>
            {save.isPending ? "Đang lưu…" : "Lưu"}
          </button>
          {channel.custom_hours ? (
            <button
              type="button"
              className={ghostBtnClass}
              disabled={save.isPending}
              onClick={() => {
                setMsg(null);
                save.mutate({ hours: "", language });
              }}
              title={`Giờ mặc định: ${channel.default_hours}`}
            >
              Về giờ mặc định
            </button>
          ) : null}
        </div>
      </form>
      {msg ? (
        <p role="status" className={cn("mt-2 text-xs", msg.ok ? "text-emerald-700" : "text-red-700")}>
          {msg.text}
        </p>
      ) : null}
    </li>
  );
}
