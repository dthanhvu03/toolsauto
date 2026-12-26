import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LogIn, PlugZap, Save, Trash2 } from "lucide-react";
import { get, send, type Ok } from "@/lib/api";
import { ago, num, when } from "@/lib/time";
import { Page } from "@/shell/Page";
import { Badge, type Tone } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Field } from "@/ui/Field";
import { Failed, Loading } from "@/ui/States";
import { Toggle } from "@/ui/Toggle";
import { say } from "@/ui/toast";
import { MuseCard } from "./MuseCard";

type Last = { provider?: string; model?: string; latency_ms?: number; fail_reason?: string; circuit_state?: string; ts?: number };
type Gateway = { enabled: boolean; base_url: string; model: string; has_key: boolean; last: Last | null };
type Gemini = { exists: boolean; valid: boolean; rejected: boolean; updated_at: number | null; error: string | null; cookies: { name: string; expires_at: number | null; expired: boolean }[] };
type Links = { gateway: Gateway; gemini: Gemini };

const KEY = ["ket-noi-ai"] as const;
const BASE = "/api/admin/ai-links";

/** Lượt gọi AI gần nhất đi đường nào: cổng chính, đường dự phòng, hay hỏng hẳn. */
function lastCall(g: Gateway): { text: string; tone: Tone; note: string } {
  const l = g.last;
  if (!g.enabled) return { text: "Đang tắt", tone: "quiet", note: "Tool gọi thẳng Gemini, không qua cổng." };
  if (!l) return { text: "Chưa gọi lần nào", tone: "quiet", note: "Bấm «Thử kết nối» để kiểm tra." };
  const at = `${l.ts ? ago(l.ts) : "chưa rõ lúc nào"}, model ${l.model || "chưa rõ"}${l.latency_ms ? `, ${num(l.latency_ms)} ms` : ""}`;
  if (l.fail_reason === "fallback_ok") return { text: "Cổng lỗi, đang chạy dự phòng", tone: "warn", note: `Lượt gần nhất ${at}. Caption vẫn viết được khi Gemini dự phòng còn suất.` };
  if (l.fail_reason && l.fail_reason !== "none") return { text: "Lượt gần nhất bị lỗi", tone: "danger", note: `${at}. Lý do: ${l.fail_reason}` };
  return { text: "Đang chạy tốt", tone: "leaf", note: `Lượt gần nhất ${at}.` };
}

function GatewayCard({ g }: { g: Gateway }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({ enabled: g.enabled, base_url: g.base_url, model: g.model, api_key: "" });
  // Máy chủ đổi (vừa lưu, hoặc sửa ở nơi khác) thì lấy theo máy chủ; số đo lượt gọi thay đổi thì không đụng chữ đang gõ.
  useEffect(() => setForm({ enabled: g.enabled, base_url: g.base_url, model: g.model, api_key: "" }), [g.enabled, g.base_url, g.model]);
  const run = useMutation({
    mutationFn: (path: string) => send<Ok>(`${BASE}/${path}`, "POST", form),
    onSuccess: (r, path) => {
      if (r.ok) say.ok(r.message); else say.fail(new Error(r.message));
      if (path === "gateway" && r.ok) setForm((x) => ({ ...x, api_key: "" }));
      qc.invalidateQueries({ queryKey: KEY });
    },
    onError: say.fail,
  });
  const dirty = form.enabled !== g.enabled || form.base_url !== g.base_url || form.model !== g.model || !!form.api_key;
  const usable = /^https?:\/\/\S+$/.test(form.base_url.trim()) && !!form.model.trim();
  const st = lastCall(g);
  const set = (k: "base_url" | "model" | "api_key") => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  return (
    <Card>
      <CardHead title="Cổng AI (9Router)" hint="Nơi tool gọi AI để viết caption, soi video và đọc bài Threads. Hỏng thì tool tự chuyển sang Gemini dự phòng." action={<Badge tone={st.tone}>{st.text}</Badge>} />
      <p className="border-b border-line bg-paper px-5 py-2.5 text-[14px] text-navy-2 wrap-anywhere">{st.note}</p>
      <form className="grid gap-4 p-5 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); if (dirty && usable) run.mutate("gateway"); }}>
        <div className="sm:col-span-2">
          <Toggle title="Gọi AI qua cổng này" checked={form.enabled} onChange={(enabled) => setForm({ ...form, enabled })}>Tắt thì mọi việc AI chuyển sang Gemini dự phòng.</Toggle>
        </div>
        <Field label="Địa chỉ cổng" type="url" inputMode="url" value={form.base_url} onChange={set("base_url")} placeholder="https://…/v1" autoComplete="off" required />
        <Field label="Model" value={form.model} onChange={set("model")} autoComplete="off" required />
        <Field wrapClass="sm:col-span-2" label={g.has_key ? "Khoá mới (bỏ trống là giữ khoá đang lưu)" : "Khoá"} type="password" value={form.api_key} onChange={set("api_key")} placeholder={g.has_key ? "Đang có khoá, không hiện ra" : "Chưa có khoá"} autoComplete="new-password" />
        <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
          <Button type="submit" busy={run.isPending} disabled={!dirty || !usable}><Save size={17} aria-hidden /> Lưu cổng AI</Button>
          <Button tone="soft" busy={run.isPending} disabled={!usable} onClick={() => run.mutate("gateway/test")}><PlugZap size={17} aria-hidden /> Thử kết nối</Button>
        </div>
        <p className="text-[13.5px] text-muted sm:col-span-2">«Thử kết nối» gửi một câu ngắn tới cổng với thông tin đang nhập, chưa lưu gì. Lưu xong web dùng ngay; Bảo trì, Threads và Studio dùng cấu hình mới sau khi khởi động lại ở màn Máy chủ.</p>
      </form>
    </Card>
  );
}

function GeminiCard({ g }: { g: Gemini }) {
  const qc = useQueryClient();
  const [ask, setAsk] = useState(false);
  const run = useMutation({
    mutationFn: (what: "login" | "clear") => send<Ok>(`${BASE}/gemini/${what}`, "POST"),
    onSuccess: (r) => { say.ok(r.message); qc.invalidateQueries({ queryKey: KEY }); },
    onError: say.fail,
    onSettled: () => setAsk(false),
  });
  const state: { text: string; tone: Tone } = g.valid ? { text: "Còn dùng được", tone: "leaf" } : g.exists ? { text: "Hết hạn", tone: "danger" } : { text: "Chưa đăng nhập", tone: "quiet" };
  return (
    <Card>
      <CardHead title="Đăng nhập Gemini trên web" hint="Cookie tài khoản Google để tool dùng Gemini bản web. Đây không phải khoá API của Gemini dự phòng." action={<Badge tone={state.tone}>{state.text}</Badge>} />
      <div className="space-y-4 p-5">
        <p className="text-[14.5px]">
          {g.error ?? (g.valid ? "Cookie đang tốt." : g.rejected ? "Google đã từ chối cookie này, cần đăng nhập lại." : g.exists ? "Cookie đã quá hạn, cần đăng nhập lại." : "Chưa có cookie nào được lưu.")}
          {g.updated_at ? <span className="text-muted"> Lưu lần cuối {ago(g.updated_at)}.</span> : null}
        </p>
        {g.cookies.length ? (
          <details>
            <summary className="flex min-h-11 cursor-pointer items-center text-[14px] font-bold text-water">Hạn của từng cookie ({g.cookies.length})</summary>
            <ul className="rounded-xl border border-line">
              {g.cookies.map((c, i) => (
                <li key={`${c.name}-${i}`} className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-3.5 py-2 text-[13.5px] first:border-t-0">
                  <code className="wrap-anywhere">{c.name}</code>
                  <span className={c.expired ? "font-bold text-danger" : "text-muted"}>{c.expires_at ? `${c.expired ? "hết hạn" : "tới"} ${when(c.expires_at)}` : "theo phiên"}</span>
                </li>
              ))}
            </ul>
          </details>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <Button tone="soft" busy={run.isPending} onClick={() => run.mutate("login")}><LogIn size={17} aria-hidden /> Đăng nhập lại Gemini</Button>
          {g.exists ? <Button tone="ghost" disabled={run.isPending} onClick={() => setAsk(true)}><Trash2 size={17} aria-hidden /> Xoá cookie</Button> : null}
        </div>
        <p className="text-[13.5px] text-muted">Nút đăng nhập mở cửa sổ Chrome trên máy chạy tool, nên anh phải ngồi ở máy đó để đăng nhập.</p>
      </div>
      <Confirm open={ask} onClose={() => setAsk(false)} title="Xoá cookie Gemini?" action="Xoá cookie" busy={run.isPending} onConfirm={() => run.mutate("clear")}>
        Tool không dùng được Gemini bản web cho tới khi anh đăng nhập lại. Khoá API không bị ảnh hưởng.
      </Confirm>
    </Card>
  );
}

export function AiLinks() {
  const q = useQuery({ queryKey: KEY, queryFn: () => get<Links>(BASE), refetchInterval: 15_000 });
  return (
    <Page title="Kết nối AI" about="Tool đang gọi AI qua đâu, còn chạy không, và chỗ đổi khoá.">
      {q.isPending ? <Card><Loading rows={6} /></Card> : q.isError ? <Card><Failed error={q.error} retry={() => q.refetch()} /></Card> : (
        <>
          <GatewayCard g={q.data.gateway} />
          <MuseCard />
          <GeminiCard g={q.data.gemini} />
        </>
      )}
    </Page>
  );
}
