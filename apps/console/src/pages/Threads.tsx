import { useEffect, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Switch } from "@ark-ui/react/switch";
import { ExternalLink, LogIn, RefreshCcw, Send, X } from "lucide-react";
import { get, send } from "@/lib/api";
import { agoIso, num, whenIso } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge, type Tone } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Segments } from "@/ui/Segments";
import { Pager } from "@/ui/Pager";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tile } from "@/ui/Tile";
import { say } from "@/ui/toast";

const BASE = "/threads-growth/api";
type Status = "pending" | "approved" | "rejected" | "posted" | "failed";
type Post = {
  id: number; post_url: string; author: string; content: string; target_bot: "cashbot" | "ai_store"; variant: "A" | "B";
  relevance_score: number; suggested_reply: string; actual_reply: string | null; status: Status; error_message: string | null;
  created_at: string; posted_at: string | null; reply_url: string | null; auto_approved: number; like_count: number; reply_count: number; author_followers: number;
};
type Quota = { allowed: boolean; reason: string; posted_last_hour: number; posted_last_day: number };
type Account = {
  key: string; handle: string; running: boolean;
  role?: { enabled: boolean; bots: string[]; own_posts: boolean };
  login?: { login_status: string; ready: boolean; login_error: string | null; logging_in?: boolean };
  quota?: Quota & { max_per_day: number; max_per_hour: number };
};
type Overview = {
  enabled: boolean;
  limits: { max_replies_per_hour: number; max_replies_per_day: number };
  login: { login_status: string; login_error: string | null; logging_in: boolean; ready: boolean };
  quota: Quota;
  accounts?: Account[];
  counts: Record<"pending" | "approved" | "posted" | "failed", number>;
  customers: { total: number; active: number; last_24h: number; by_channel: Record<string, { customers: number; active: number }>; errors: string[] };
};
type OwnPost = { id: number; slot: string; kind: "deal" | "sale"; text: string; status: "posted" | "failed" | "skipped"; post_url: string | null; error_message: string | null; created_at: string };
type Followup = { id: number; author: string; comment: string; post_url: string; reply_text: string | null; reply_url: string | null; status: "answered" | "skipped" | "failed"; error_message: string | null; created_at: string };

const BOT: Record<string, string> = { cashbot: "Cashbot", ai_store: "AI Store" };
const TABS: { value: Status; label: string }[] = [
  { value: "pending", label: "Chờ anh duyệt" },
  { value: "approved", label: "Đã duyệt, chờ đăng" },
  { value: "posted", label: "Đã trả lời" },
  { value: "failed", label: "Đăng lỗi" },
];
const SMALL: Record<string, { text: string; tone: Tone }> = {
  posted: { text: "Đã đăng", tone: "leaf" }, answered: { text: "Đã trả lời", tone: "leaf" },
  skipped: { text: "Bỏ qua", tone: "quiet" }, failed: { text: "Lỗi", tone: "danger" },
};

function useAct() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ run }: { run: () => Promise<unknown>; done: string }) => run(),
    onSuccess: (_r, v) => {
      say.ok(v.done);
      qc.invalidateQueries({ queryKey: ["threads"] });
    },
    onError: say.fail,
  });
}

function Toggle({ checked, disabled, label, onChange }: { checked: boolean; disabled?: boolean; label: string; onChange: (on: boolean) => void }) {
  return (
    <Switch.Root checked={checked} disabled={disabled} onCheckedChange={(d) => onChange(d.checked)} className="flex min-h-11 cursor-pointer items-center gap-3 data-[disabled]:cursor-not-allowed data-[disabled]:opacity-55">
      <Switch.Control className="flex h-7 w-12 items-center rounded-full bg-[#b9d3c6] p-0.5 transition-colors data-[state=checked]:bg-leaf">
        <Switch.Thumb className="h-6 w-6 rounded-full bg-white shadow transition-transform data-[state=checked]:translate-x-5" />
      </Switch.Control>
      <Switch.Label className="text-[15px] font-bold">{label}</Switch.Label>
      <Switch.HiddenInput />
    </Switch.Root>
  );
}

function Control({ ov }: { ov: Overview }) {
  const act = useAct();
  // Tài khoản đang tạm nghỉ mà mất đăng nhập thì không ảnh hưởng: chỉ tính các tài khoản đang cho chạy.
  const on = (ov.accounts ?? []).filter((a) => a.role?.enabled);
  const ready = on.filter((a) => a.login?.ready);
  const lost = on.filter((a) => !a.login?.ready);
  const blocked = !ov.enabled && ready.length === 0 && !ov.login.ready;
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-x-8 gap-y-3 px-5 py-4">
        <Toggle
          checked={ov.enabled}
          disabled={act.isPending || blocked}
          label={ov.enabled ? "Đang tự tìm và trả lời bài" : "Đang tắt"}
          onChange={(on) => act.mutate({ run: () => send(`${BASE}/toggle`, "POST", { enabled: on }), done: on ? "Đã bật kéo khách trên Threads." : "Đã tắt kéo khách trên Threads." })}
        />
        <div className="flex flex-wrap items-center gap-2">
          {ready.map((a) => <Badge key={a.key} tone="leaf">@{a.handle.replace(/^@/, "")} đã đăng nhập</Badge>)}
          {lost.map((a) => <Badge key={a.key} tone="danger">@{a.handle.replace(/^@/, "")} mất đăng nhập</Badge>)}
          {on.length === 0 ? <Badge tone="warn">Chưa cho tài khoản nào chạy</Badge> : null}
        </div>
        <p className="text-[14px] text-muted">
          Đã trả lời <b className="tnum text-ink">{ov.quota.posted_last_hour}</b> / {ov.limits.max_replies_per_hour} bài trong giờ này, <b className="tnum text-ink">{ov.quota.posted_last_day}</b> / {ov.limits.max_replies_per_day} bài hôm nay.
        </p>
      </div>
      {blocked ? <p className="border-t border-line bg-warn-soft px-5 py-2.5 text-[14px] font-semibold text-warn">Phải có ít nhất một tài khoản đang cho chạy và đã đăng nhập thì mới bật được. Xem phần «Tài khoản».</p> : null}
      {ov.enabled && !ov.quota.allowed && ov.quota.reason ? <p className="border-t border-line px-5 py-2.5 text-[14px] text-navy-2">Bài kế tiếp đang chờ: {ov.quota.reason}</p> : null}
    </Card>
  );
}

function Accounts({ rows }: { rows: Account[] }) {
  const act = useAct();
  return (
    <Card>
      <CardHead title="Tài khoản Threads" hint="Mỗi tài khoản tìm khách cho bot nào và hôm nay đã trả lời bao nhiêu bài." />
      <ul>
        {rows.map((a) => (
          <li key={a.key} className="grid gap-x-6 gap-y-2 border-t border-line px-5 py-3.5 first:border-t-0 md:grid-cols-[minmax(0,1fr)_auto] md:items-center">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[16px] font-extrabold">@{a.handle.replace(/^@/, "")}</span>
                {a.login?.ready ? <Badge tone="leaf">Đã đăng nhập</Badge> : <Badge tone="danger">Chưa đăng nhập</Badge>}
                {a.running ? <Badge tone="water">Đang chạy</Badge> : null}
                {(a.role?.bots ?? []).map((b) => <Badge key={b}>{BOT[b] ?? b}</Badge>)}
                {a.role?.own_posts ? <Badge>Tự đăng bài</Badge> : null}
              </div>
              <p className="mt-1 text-[13.5px] text-muted">
                {a.quota ? `Hôm nay ${a.quota.posted_last_day} / ${a.quota.max_per_day} bài · giờ này ${a.quota.posted_last_hour} / ${a.quota.max_per_hour} bài` : "Chưa có số liệu hôm nay"}
                {a.quota && !a.quota.allowed && a.quota.reason ? ` · đang chờ: ${a.quota.reason}` : ""}
              </p>
              {a.login?.login_error && !a.login.ready ? <p className="mt-1 text-[13.5px] font-semibold text-danger wrap-anywhere">{a.login.login_error.slice(0, 200)}</p> : null}
            </div>
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
            {a.login?.logging_in ? <Badge tone="warn">Đang mở cửa sổ đăng nhập…</Badge> : a.login && !a.login.ready ? (
              <Button tone="soft" size="sm" busy={act.isPending} onClick={() => act.mutate({ run: () => send(`${BASE}/login`, "POST", { account: a.key }), done: `Đã mở cửa sổ đăng nhập cho @${a.handle} trên máy chủ.` })}>
                <LogIn size={15} aria-hidden /> Đăng nhập lại
              </Button>
            ) : null}
            {a.role ? (
              <Toggle
                checked={a.role.enabled}
                disabled={act.isPending}
                label={a.role.enabled ? "Cho chạy" : "Tạm nghỉ"}
                onChange={(on) => act.mutate({ run: () => send(`${BASE}/accounts/${encodeURIComponent(a.key)}`, "POST", { enabled: on }), done: on ? `@${a.handle} được chạy lại.` : `@${a.handle} tạm nghỉ.` })}
              />
            ) : null}
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function PostCard({ post }: { post: Post }) {
  const [text, setText] = useState(post.suggested_reply);
  const [more, setMore] = useState(false);
  const act = useAct();
  const editable = post.status === "pending" || post.status === "failed";
  const long = post.content.length > 280;
  const score: Tone = post.relevance_score >= 80 ? "leaf" : post.relevance_score >= 60 ? "water" : "quiet";
  const other = post.variant === "A" ? "B" : "A";

  return (
    <li className="border-t border-line px-5 py-4 first:border-t-0">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={score}>Hợp {post.relevance_score} / 100</Badge>
        <Badge tone="water">Cho {BOT[post.target_bot] ?? post.target_bot} · kiểu {post.variant}</Badge>
        {post.auto_approved === 1 ? <Badge>Tự duyệt</Badge> : null}
        <span className="text-[13.5px] text-muted">
          @{post.author} · {num(post.author_followers)} người theo dõi · {num(post.like_count)} thích · {num(post.reply_count)} trả lời · thấy {agoIso(post.created_at)}
        </span>
        <a href={post.post_url} target="_blank" rel="noreferrer" className="inline-flex min-h-10 items-center gap-1 text-[13.5px] font-bold text-water hover:underline sm:min-h-0">
          Mở bài gốc <ExternalLink size={13} aria-hidden />
        </a>
      </div>

      <p className="mt-2 whitespace-pre-line text-[14.5px] text-navy-2 wrap-anywhere">{long && !more ? `${post.content.slice(0, 280)}…` : post.content}</p>
      {long ? <button type="button" onClick={() => setMore(!more)} className="mt-1 text-[13.5px] font-bold text-water hover:underline">{more ? "Thu gọn" : "Xem hết bài"}</button> : null}

      {editable ? (
        <>
          <label htmlFor={`reply-${post.id}`} className="mt-3 block text-[13.5px] font-bold text-navy-2">Câu trả lời sẽ đăng</label>
          <textarea id={`reply-${post.id}`} rows={3} value={text} onChange={(e) => setText(e.target.value)} className="mt-1.5 w-full rounded-xl border border-line bg-paper px-3.5 py-2.5 text-[16px] leading-snug hover:border-leaf" />
          {post.error_message ? <p className="mt-1.5 text-[14px] font-semibold text-danger wrap-anywhere">Lần trước lỗi: {post.error_message}</p> : null}
          <div className="mt-2.5 flex flex-wrap gap-2">
            <Button size="sm" busy={act.isPending} disabled={!text.trim()} onClick={() => act.mutate({ run: () => send(`${BASE}/posts/${post.id}/approve`, "POST", { reply: text }), done: "Đã duyệt, tool sẽ đăng câu trả lời này." })}>
              <Send size={15} aria-hidden /> {post.status === "failed" ? "Đăng lại" : "Duyệt đăng"}
            </Button>
            <Button tone="soft" size="sm" busy={act.isPending} onClick={() => act.mutate({ run: async () => { const r = await send<{ post: Post }>(`${BASE}/posts/${post.id}/switch`, "POST", {}); setText(r.post.suggested_reply); }, done: `AI đã viết lại theo kiểu ${other}.` })}>
              <RefreshCcw size={15} aria-hidden /> AI viết lại kiểu {other}
            </Button>
            <Button tone="ghost" size="sm" busy={act.isPending} onClick={() => act.mutate({ run: () => send(`${BASE}/posts/${post.id}/reject`, "POST"), done: "Đã bỏ bài này." })}>
              <X size={15} aria-hidden /> Bỏ bài này
            </Button>
          </div>
        </>
      ) : (
        <div className="mt-3 rounded-xl bg-leaf-soft px-3.5 py-2.5">
          <p className="text-[13px] font-bold text-leaf-deep">{post.status === "posted" ? `Đã trả lời ${agoIso(post.posted_at)}` : "Câu trả lời đã duyệt"}</p>
          <p className="mt-1 whitespace-pre-line text-[14.5px] wrap-anywhere">{post.actual_reply || post.suggested_reply}</p>
          <div className="mt-2 flex flex-wrap items-center gap-3">
            {post.reply_url ? <a href={post.reply_url} target="_blank" rel="noreferrer" className="inline-flex min-h-10 items-center gap-1 text-[13.5px] font-bold text-water hover:underline sm:min-h-0">Mở câu trả lời <ExternalLink size={13} aria-hidden /></a> : null}
            {post.status === "approved" ? (
              <Button tone="ghost" size="sm" busy={act.isPending} onClick={() => act.mutate({ run: () => send(`${BASE}/posts/${post.id}/reject`, "POST"), done: "Đã rút lại, không đăng nữa." })}>
                <X size={15} aria-hidden /> Rút lại
              </Button>
            ) : null}
          </div>
        </div>
      )}
    </li>
  );
}

const PER_PAGE = 10;

function Queue({ counts }: { counts: Overview["counts"] }) {
  const f = useFilters();
  const tab = (TABS.find((t) => t.value === f.get("loc"))?.value ?? "pending") as Status;
  const q = useQuery({
    queryKey: ["threads", "posts", tab, f.page],
    queryFn: () => get<{ items: Post[]; total: number }>(`${BASE}/posts?status=${tab}&limit=${PER_PAGE}&offset=${(f.page - 1) * PER_PAGE}`),
    refetchInterval: 60_000,
    placeholderData: keepPreviousData,
  });
  // Duyệt hết bài của trang cuối thì lùi về trang còn bài.
  const last = q.data && !q.isPlaceholderData ? Math.max(1, Math.ceil(q.data.total / PER_PAGE)) : null;
  useEffect(() => { if (last && f.page > last) f.set({ trang: last }); }, [last, f]);
  return (
    <Card>
      <div className="border-b border-line px-5 py-4">
        <h2 className="mb-3 text-[17px]">Bài người khác đăng mà tool muốn trả lời</h2>
        <Segments label="Lọc theo tình trạng" value={tab} onChange={(v) => f.set({ loc: v === "pending" ? null : v })} items={TABS.map((t) => ({ ...t, count: counts[t.value as keyof Overview["counts"]] }))} />
      </div>
      {q.isPending ? (
        <Loading rows={5} />
      ) : q.isError ? (
        <Failed error={q.error} retry={() => q.refetch()} />
      ) : q.data.items.length === 0 ? (
        <Empty title={tab === "pending" ? "Không có bài nào chờ duyệt" : "Chưa có bài nào ở mục này"}>{tab === "pending" ? "Bài mới hiện ở đây sau mỗi lượt tool quét Threads." : undefined}</Empty>
      ) : (
        <>
          <ul className={q.isPlaceholderData ? "opacity-60" : undefined}>
            {q.data.items.map((p) => <PostCard key={`${p.id}:${p.status}:${p.variant}`} post={p} />)}
          </ul>
          <Pager total={q.data.total} pageSize={PER_PAGE} page={f.page} onPage={(p) => f.set({ trang: p })} unit="bài" />
        </>
      )}
    </Card>
  );
}

function Side() {
  const own = useQuery({ queryKey: ["threads", "own"], queryFn: () => get<{ items: OwnPost[] }>(`${BASE}/own-posts?limit=10`) });
  const fol = useQuery({ queryKey: ["threads", "followups"], queryFn: () => get<{ items: Followup[] }>(`${BASE}/followups?limit=10`) });
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Card>
        <CardHead title="Bài tool tự đăng" hint="10 bài gần nhất trên trang của mình." />
        {own.isPending ? <Loading rows={3} /> : own.isError ? <Failed error={own.error} retry={() => own.refetch()} /> : own.data.items.length === 0 ? <Empty title="Chưa tự đăng bài nào" /> : (
          <ul>
            {own.data.items.map((p) => (
              <li key={p.id} className="border-t border-line px-5 py-3 first:border-t-0">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={SMALL[p.status]?.tone}>{SMALL[p.status]?.text ?? p.status}</Badge>
                  <span className="text-[13.5px] text-muted">{p.kind === "deal" ? "Bài deal" : "Bài đợt sale"} · khung {p.slot} · {whenIso(p.created_at)}</span>
                  {p.post_url ? <a href={p.post_url} target="_blank" rel="noreferrer" className="inline-flex min-h-10 items-center gap-1 text-[13.5px] font-bold text-water hover:underline sm:min-h-0">Mở bài <ExternalLink size={13} aria-hidden /></a> : null}
                </div>
                <p className="mt-1 line-clamp-3 whitespace-pre-line text-[14.5px] wrap-anywhere">{p.text}</p>
                {p.error_message ? <p className="mt-1 text-[13.5px] font-semibold text-danger wrap-anywhere">{p.error_message}</p> : null}
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card>
        <CardHead title="Khách bình luận lại" hint="10 bình luận gần nhất dưới câu trả lời của mình, và tool đã đáp gì." />
        {fol.isPending ? <Loading rows={3} /> : fol.isError ? <Failed error={fol.error} retry={() => fol.refetch()} /> : fol.data.items.length === 0 ? <Empty title="Chưa có ai bình luận lại" /> : (
          <ul>
            {fol.data.items.map((r) => (
              <li key={r.id} className="border-t border-line px-5 py-3 first:border-t-0">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={SMALL[r.status]?.tone}>{SMALL[r.status]?.text ?? r.status}</Badge>
                  <span className="text-[13.5px] text-muted">@{r.author} · {whenIso(r.created_at)}</span>
                  <a href={r.reply_url || r.post_url} target="_blank" rel="noreferrer" className="inline-flex min-h-10 items-center gap-1 text-[13.5px] font-bold text-water hover:underline sm:min-h-0">Mở <ExternalLink size={13} aria-hidden /></a>
                </div>
                <p className="mt-1 text-[14.5px] wrap-anywhere"><b>Khách:</b> {r.comment}</p>
                {r.reply_text ? <p className="mt-0.5 text-[14.5px] text-navy-2 wrap-anywhere"><b>Tool đáp:</b> {r.reply_text}</p> : null}
                {r.error_message ? <p className="mt-1 text-[13.5px] font-semibold text-danger wrap-anywhere">{r.error_message}</p> : null}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

const VIEWS = [{ value: "", label: "Bài cần trả lời" }, { value: "tai-khoan", label: "Tài khoản" }, { value: "bai-minh", label: "Bài của mình" }];

export function Threads() {
  const f = useFilters();
  const view = VIEWS.some((v) => v.value === f.get("xem")) ? f.get("xem") : "";
  const q = useQuery({ queryKey: ["threads", "overview"], queryFn: () => get<Overview>(`${BASE}/overview`), refetchInterval: 30_000 });
  const ov = q.data;
  return (
    <Page title="Threads kéo khách" about="Tool tìm bài trên Threads đang hỏi đúng thứ bot giải quyết được, trả lời kèm link bot để kéo khách về.">
      {q.isPending ? (
        <Card><Loading rows={5} /></Card>
      ) : q.isError || !ov ? (
        <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
      ) : (
        <>
          <Control ov={ov} />
          <Segments label="Phần đang xem" items={VIEWS} value={view} onChange={(v) => f.set({ xem: v, loc: "" })} />
          {view === "" ? (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4">
              <Tile label="Khách về từ Threads" value={num(ov.customers.total)} note={`${num(ov.customers.last_24h)} người trong 24 giờ qua`} />
              <Tile label="Còn dùng bot" value={num(ov.customers.active)} note={ov.customers.total ? `${Math.round((ov.customers.active / ov.customers.total) * 100)}% số khách đã về` : undefined} tone="good" />
              <Tile label="Bài chờ anh duyệt" value={num(ov.counts.pending)} note={`${num(ov.counts.failed)} bài đăng lỗi`} />
            </div>
          ) : null}
          {ov.customers.errors.length ? <p className="rounded-2xl bg-warn-soft px-5 py-3 text-[14px] font-semibold text-warn wrap-anywhere">{ov.customers.errors.join(" · ")}</p> : null}
          {view === "tai-khoan" ? <Accounts rows={ov.accounts ?? []} /> : view === "bai-minh" ? <Side /> : <Queue counts={ov.counts} />}
        </>
      )}
    </Page>
  );
}
