import { useState } from "react";
import { FileUpload } from "@ark-ui/react/file-upload";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp, Gauge, LoaderCircle, LogIn, MessageCircle, Plus, Power, RefreshCw, Trash2 } from "lucide-react";
import { get, send, type Ok } from "@/lib/api";
import { ago, num, when } from "@/lib/time";
import { Area } from "@/ui/Area";
import { Badge, type Tone } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Field } from "@/ui/Field";
import { Failed, Loading } from "@/ui/States";
import { say } from "@/ui/toast";

type State = "ok" | "off" | "invalid" | "cooling";
type Account = { id: string; label: string; state: State; error: string | null; last_used_at: number | null; renewed_at: number | null; expires_at: number | null; success: number; fail: number; quota: { plan: string | null; used_pct: number | null; checked_at: number } | null };
type Login = { step: "none" | "opening" | "waiting" | "saving" | "checking" | "done" | "error"; message: string; at: number | null; running: boolean };
type Muse = { running: boolean; error: string | null; accounts: Account[]; calls: number; errors: number; login: Login };
type Answer = { ok: boolean; answer: string; seconds: number };

const KEY = ["ket-noi-ai", "muse"] as const;
const BASE = "/api/admin/muse";
const STATE: Record<State, { text: string; tone: Tone }> = {
  ok: { text: "Dùng được", tone: "leaf" },
  off: { text: "Đang tắt", tone: "quiet" },
  invalid: { text: "Hết phiên", tone: "danger" },
  cooling: { text: "Đang nghỉ", tone: "warn" },
};

function AccountRow({ a }: { a: Account }) {
  const qc = useQueryClient();
  const [ask, setAsk] = useState(false);
  const run = useMutation({
    mutationFn: (what: "renew" | "quota" | "on" | "off" | "remove") => send<Ok>(`${BASE}/accounts/${a.id}/${what}`, "POST"),
    onSuccess: (r) => (r.ok ? say.ok(r.message) : say.fail(new Error(r.message))),
    onError: say.fail,
    onSettled: () => { setAsk(false); qc.invalidateQueries({ queryKey: KEY }); },
  });
  const q = a.quota;
  return (
    <li className="space-y-2.5 border-t border-line px-4 py-3.5 first:border-t-0">
      <div className="flex flex-wrap items-center gap-2">
        <b className="min-w-0 text-[15px] wrap-anywhere">{a.label}</b>
        <Badge tone={STATE[a.state].tone}>{STATE[a.state].text}</Badge>
      </div>
      <p className="text-[13.5px] text-muted wrap-anywhere">
        {num(a.success)} lượt được, {num(a.fail)} lượt lỗi{a.last_used_at ? `, dùng ${ago(a.last_used_at)}` : ""}
        {q ? `. Tuần này dùng ${q.used_pct ?? "?"}%${q.plan ? ` (${q.plan})` : ""}` : ""}
        {a.expires_at ? `. Đăng nhập tới ${when(a.expires_at)}` : ""}
      </p>
      {a.error && a.state !== "ok" ? <p className="text-[13.5px] text-danger wrap-anywhere">{a.error}</p> : null}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" tone="soft" busy={run.isPending} onClick={() => run.mutate("renew")}><RefreshCw size={16} aria-hidden /> Kiểm tra lại</Button>
        <Button size="sm" tone="ghost" disabled={run.isPending || a.state !== "ok"} onClick={() => run.mutate("quota")}><Gauge size={16} aria-hidden /> Xem hạn mức</Button>
        <Button size="sm" tone="ghost" disabled={run.isPending} onClick={() => run.mutate(a.state === "off" ? "on" : "off")}><Power size={16} aria-hidden /> {a.state === "off" ? "Bật" : "Tạm tắt"}</Button>
        <Button size="sm" tone="ghost" disabled={run.isPending} onClick={() => setAsk(true)}><Trash2 size={16} aria-hidden /> Gỡ</Button>
      </div>
      <Confirm open={ask} onClose={() => setAsk(false)} title={`Gỡ ${a.label}?`} action="Gỡ tài khoản" busy={run.isPending} onConfirm={() => run.mutate("remove")}>
        Cookie lưu trong máy bị xoá. Tài khoản Muse của anh không bị ảnh hưởng.
      </Confirm>
    </li>
  );
}

const MAX_FILE = 3_000_000;

/** Một chạm: mở cửa sổ Chromium trên máy chủ, chủ bot đăng nhập, máy tự lấy cookie và nối. */
function LoginBox({ login }: { login: Login }) {
  const qc = useQueryClient();
  const open = useMutation({
    mutationFn: () => send<Ok>(`${BASE}/login`, "POST"),
    onSuccess: (r) => (r.ok ? say.ok(r.message) : say.fail(new Error(r.message))),
    onError: say.fail,
    onSettled: () => qc.invalidateQueries({ queryKey: KEY }),
  });
  const busy = open.isPending || login.running;
  return (
    <div className="space-y-3">
      <p className="text-[14.5px] text-navy-2">Bấm nút, một cửa sổ Chromium mở ngay trên máy chủ. Anh đăng nhập muse.ai trong đó rồi thôi, phần còn lại máy tự làm.</p>
      <Button busy={busy} onClick={() => open.mutate()}>
        <LogIn size={17} aria-hidden /> {login.running ? "Cửa sổ đang mở" : "Mở cửa sổ đăng nhập"}
      </Button>
      {login.step !== "none" ? (
        <p className={`flex items-center gap-2 text-[14px] ${login.step === "error" ? "text-danger" : login.step === "done" ? "text-leaf-deep" : "text-navy-2"}`} role="status">
          {login.running ? <LoaderCircle size={16} className="shrink-0 animate-spin" aria-hidden /> : null}
          <span className="wrap-anywhere">{login.message}{login.at ? ` (${ago(login.at)})` : ""}</span>
        </p>
      ) : null}
    </div>
  );
}

function AddForm({ login, first }: { login: Login; first: boolean }) {
  const qc = useQueryClient();
  const [label, setLabel] = useState("");
  const [cookies, setCookies] = useState("");
  const add = useMutation({
    mutationFn: (text: string) => send<Ok>(`${BASE}/accounts`, "POST", { label, cookies: text }),
    onSuccess: (r) => {
      if (r.ok) { say.ok(r.message); setLabel(""); } else say.fail(new Error(r.message));
      setCookies("");
    },
    onError: say.fail,
    onSettled: () => qc.invalidateQueries({ queryKey: KEY }),
  });
  return (
    <details open={first}>
      <summary className="flex min-h-11 cursor-pointer items-center text-[14px] font-bold text-water">{first ? "Nối tài khoản Muse" : "Đăng nhập lại hoặc nối thêm"}</summary>
      <div className="grid gap-4 pt-1">
        <LoginBox login={login} />
        <details>
          <summary className="flex min-h-11 cursor-pointer items-center text-[14px] font-bold text-water">Cách khác: đưa cookie sẵn có</summary>
          <div className="grid gap-4 pt-1">
            <Field label="Tên gợi nhớ (không bắt buộc)" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Ví dụ: Muse phụ" maxLength={60} autoComplete="off" />
            <FileUpload.Root
              maxFiles={1}
              maxFileSize={MAX_FILE}
              acceptedFiles={[]}
              disabled={add.isPending}
              onFileAccept={async ({ files }) => { if (files[0]) add.mutate(await files[0].text()); }}
              onFileReject={({ files }) => { if (files.length) say.fail(new Error("Mỗi lần một file, tối đa 3 MB.")); }}
            >
              <FileUpload.Dropzone className="flex min-h-28 w-full cursor-pointer flex-col items-center justify-center gap-1.5 rounded-xl border-2 border-dashed border-leaf bg-leaf-soft px-4 py-5 text-center data-[dragging]:bg-[#c2e8d3]">
                {add.isPending ? <LoaderCircle size={24} className="animate-spin text-leaf-deep" aria-hidden /> : <FileUp size={24} className="text-leaf-deep" aria-hidden />}
                <b className="text-[15px] text-leaf-deep">{add.isPending ? "Đang nối với Muse" : "Chọn hoặc thả file cookie vào đây"}</b>
                <span className="text-[13.5px] text-navy-2">Nhận cookies.txt, JSON, HAR.</span>
              </FileUpload.Dropzone>
              <FileUpload.HiddenInput aria-label="File cookie Muse" />
            </FileUpload.Root>
            <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); if (cookies.trim().length >= 10) add.mutate(cookies); }}>
              <Area label="Hoặc dán cookie" mono value={cookies} onChange={(e) => setCookies(e.target.value)} placeholder="hatch_sess=…; hatch_native_auth_device=…" autoComplete="off" spellCheck={false} />
              <div><Button type="submit" tone="soft" busy={add.isPending} disabled={cookies.trim().length < 10}><Plus size={17} aria-hidden /> Nối bằng cookie đã dán</Button></div>
            </form>
          </div>
        </details>
      </div>
    </details>
  );
}

function AskMuse() {
  const qc = useQueryClient();
  const [text, setText] = useState("Viết một câu chào khách mua đồ gia dụng.");
  const run = useMutation({ mutationFn: () => send<Answer>(`${BASE}/ask`, "POST", { text }), onError: say.fail, onSettled: () => qc.invalidateQueries({ queryKey: KEY }) });
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (text.trim()) run.mutate(); }}>
      <div className="flex flex-wrap items-end gap-2">
        <Field wrapClass="w-full sm:w-auto sm:flex-1" label="Hỏi thử Muse" value={text} onChange={(e) => setText(e.target.value)} maxLength={500} />
        <Button type="submit" tone="soft" busy={run.isPending} disabled={!text.trim()}><MessageCircle size={17} aria-hidden /> {run.isPending ? "Đang chờ Muse" : "Hỏi thử"}</Button>
      </div>
      {run.data ? (
        <div className="rounded-xl bg-leaf-soft px-4 py-3" role="status">
          <p className="whitespace-pre-wrap text-[14.5px] wrap-anywhere">{run.data.answer || "Muse không trả lời gì."}</p>
          <p className="mt-1.5 text-[13px] text-muted">Mất {String(run.data.seconds).replace(".", ",")} giây</p>
        </div>
      ) : null}
    </form>
  );
}

/** Dịch vụ muse2api chạy riêng trong máy: nối tài khoản, xem còn dùng được không, hỏi thử. */
export function MuseCard() {
  const q = useQuery({ queryKey: KEY, queryFn: () => get<Muse>(BASE), refetchInterval: (query) => (query.state.data?.login.running ? 3_000 : 15_000) });
  if (q.isPending) return <Card><Loading rows={3} /></Card>;
  if (q.isError) return <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>;
  const m = q.data;
  const ready = m.accounts.some((a) => a.state === "ok");
  const st: { text: string; tone: Tone } = !m.running ? { text: "Chưa chạy", tone: "danger" } : ready ? { text: "Sẵn sàng", tone: "leaf" } : { text: m.accounts.length ? "Không dùng được" : "Chưa nối tài khoản", tone: "warn" };
  return (
    <Card>
      <CardHead title="Muse" hint="Gọi Muse bằng tài khoản của anh. Hiện chưa việc nào của tool dùng cổng này." action={<Badge tone={st.tone}>{st.text}</Badge>} />
      {m.running ? (
        <div className="space-y-4 p-5">
          {m.accounts.length ? <ul className="rounded-xl border border-line">{m.accounts.map((a) => <AccountRow key={a.id} a={a} />)}</ul> : null}
          {ready ? <AskMuse /> : null}
          <AddForm key={m.accounts.length ? "them" : "dau"} login={m.login} first={!m.accounts.length} />
          {m.calls ? <p className="text-[13.5px] text-muted">24 giờ qua: {num(m.calls)} lượt gọi, {num(m.errors)} lượt lỗi.</p> : null}
        </div>
      ) : <p className="p-5 text-[14.5px] wrap-anywhere">{m.error}</p>}
    </Card>
  );
}
