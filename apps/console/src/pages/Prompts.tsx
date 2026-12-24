import { toLogin } from "@/lib/returnPath";
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, FlaskConical, Save } from "lucide-react";
import { get, send } from "@/lib/api";
import { cn } from "@/lib/cn";
import { num } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Field } from "@/ui/Field";
import { Pick } from "@/ui/Pick";
import { Failed, Loading } from "@/ui/States";
import { say } from "@/ui/toast";

type Item = { id: string; key: string; label: string; chars: number; value: string };
type Studio = { personas: Item[]; configs: Item[]; platforms: Item[] };
type TestResult = { kind: "ok" | "warn" | "raw" | "error"; verdict: string; lines: string[] };

/** Tên máy chủ đặt nửa Anh nửa Việt («Visual Hook Rules», «Tổng Hợp (General)»): gọi lại theo việc nó làm. */
const NAMES: Record<string, { name: string; about: string }> = {
  "ai.prompt.general": { name: "Tổng hợp", about: "Giọng viết caption cho video không thuộc ngách nào bên dưới." },
  "ai.prompt.beauty": { name: "Mỹ phẩm, làm đẹp", about: "Giọng viết caption cho video ngách làm đẹp." },
  "ai.prompt.fashion": { name: "Thời trang", about: "Giọng viết caption cho video ngách thời trang." },
  "ai.prompt.tech": { name: "Công nghệ", about: "Giọng viết caption cho video ngách công nghệ." },
  "ai.prompt.home": { name: "Gia dụng, nhà cửa", about: "Giọng viết caption cho video ngách gia dụng." },
  "ai.prompt.funny": { name: "Hài hước", about: "Giọng viết caption cho video giải trí." },
  "ai.prompt.visual_hook": { name: "Cách soi 3 giây đầu video", about: "Dặn AI nhìn các khung hình đầu để tìm điểm hút mắt. Áp cho mọi ngách." },
  "ai.prompt.engagement_secrets": { name: "Mẹo tăng tương tác", about: "Quy tắc viết để người xem dừng lại và bình luận. Áp cho mọi ngách." },
  "ai.fallback_caption_pool": { name: "Caption dự phòng", about: "Dùng khi AI lỗi, không viết được caption. Mỗi câu cách nhau bằng dấu |." },
  "ai.fallback_hashtag_pool": { name: "Hashtag dự phòng", about: "Dùng khi AI lỗi. Mỗi bộ hashtag cách nhau bằng dấu |." },
  THREADS_AI_PROMPT: { name: "Bài đăng Threads", about: "Lời dặn AI khi viết lại tin thành bài Threads." },
};
const nameOf = (i: Item) => NAMES[i.key]?.name ?? i.label;

/** Đường chạy thử của máy chủ trả một mẩu HTML: lấy kết luận và từng dòng chữ ra. */
function readTest(html: string): TestResult {
  const box = new DOMParser().parseFromString(html, "text/html").body.firstElementChild;
  if (!box) return { kind: "error", verdict: "Máy chủ không trả kết quả", lines: [] };
  const parts = [...box.children].filter((el) => el.tagName !== "HR");
  const cls = box.className;
  const kind = cls.includes("emerald") ? "ok" : cls.includes("orange") ? "warn" : cls.includes("rose") ? "error" : "raw";
  const lines = parts.slice(1).flatMap((el) => (el.tagName === "UL" ? [...el.children].map((li) => `• ${li.textContent?.trim() ?? ""}`) : [el.textContent?.trim() ?? ""])).filter(Boolean);
  return { kind, verdict: { ok: "AI viết được, đủ caption và hashtag", warn: "AI trả lời nhưng thiếu phần bắt buộc", raw: "AI trả lời nhưng không đúng khuôn caption", error: "Chạy thử không được" }[kind], lines };
}

function TestBench({ personas }: { personas: Item[] }) {
  const [topic, setTopic] = useState("");
  const [niche, setNiche] = useState(personas[0]?.id ?? "general");
  const run = useMutation({
    mutationFn: async () => {
      const body = new URLSearchParams({ prompt_content: topic.trim(), niche });
      const r = await fetch("/app/ai-studio/test-run", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body });
      if (r.redirected && new URL(r.url).pathname.startsWith("/login")) { toLogin(); throw new Error("Hết phiên đăng nhập."); }
      if (!r.ok) throw new Error(`Máy chủ báo lỗi ${r.status}.`);
      return readTest(await r.text());
    },
    onError: say.fail,
  });
  const t = run.data;
  return (
    <Card>
      <CardHead title="Chạy thử" hint="Gọi AI thật một lần với các lời dặn đã lưu. Thay đổi chưa lưu ở trên không được tính." />
      <form className="grid gap-3 px-5 pb-5 pt-4 lg:grid-cols-[minmax(0,1fr)_14rem_auto] lg:items-end" onSubmit={(e) => { e.preventDefault(); if (topic.trim()) run.mutate(); }}>
        <Field label="Nội dung muốn AI viết thử" placeholder="Ví dụ: 3 cách chăm sóc da mặt mùa hanh" value={topic} onChange={(e) => setTopic(e.target.value)} />
        <Pick label="Ngách" value={niche} onChange={(v) => setNiche(v || niche)} options={personas.map((p) => ({ value: p.id, label: nameOf(p) }))} />
        <Button type="submit" tone="navy" busy={run.isPending} disabled={!topic.trim()}><FlaskConical size={17} aria-hidden /> Chạy thử</Button>
      </form>
      {run.isPending ? <p className="border-t border-line px-5 py-3 text-[14.5px] text-muted" role="status">Đang chờ AI trả lời, thường mất vài giây…</p> : null}
      {t && !run.isPending ? (
        <div className={cn("border-t border-line px-5 py-4", t.kind === "ok" ? "bg-leaf-soft/50" : t.kind === "error" ? "bg-danger-soft" : "bg-warn-soft")} role="status">
          <p className={cn("flex items-center gap-2 font-extrabold", t.kind === "ok" ? "text-leaf-deep" : t.kind === "error" ? "text-danger" : "text-warn")}>
            {t.kind === "ok" ? <CircleCheck size={18} aria-hidden /> : <CircleAlert size={18} aria-hidden />} {t.verdict}
          </p>
          <div className="mt-2 space-y-2 text-[14.5px]">
            {t.lines.map((l, i) => <p key={i} className={cn("whitespace-pre-line wrap-anywhere", t.kind === "ok" && i === 0 && "font-bold")}>{l}</p>)}
          </div>
        </div>
      ) : null}
    </Card>
  );
}

export function Prompts() {
  const qc = useQueryClient();
  const f = useFilters();
  const areaId = useId();
  const q = useQuery({ queryKey: ["ai-studio"], queryFn: () => get<Studio>("/api/admin/ai-studio"), refetchOnWindowFocus: false });
  // Bản đang gõ của từng mục: đổi mục khác không mất chữ chưa lưu.
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const d = q.data;
  const groups = d ? [
    { title: "Giọng viết theo ngách", items: d.personas },
    { title: "Quy tắc chung và dự phòng", items: d.configs },
    { title: "Riêng từng nền tảng", items: d.platforms },
  ] : [];
  const all = groups.flatMap((g) => g.items);
  const current = all.find((i) => i.key === f.get("muc")) ?? all[0];
  const text = current ? drafts[current.key] ?? current.value : "";
  const dirty = (i: Item) => drafts[i.key] !== undefined && drafts[i.key] !== i.value;
  const drop = (key: string) => setDrafts((m) => { const n = { ...m }; delete n[key]; return n; });

  const save = useMutation({
    mutationFn: (v: { key: string; value: string }) => send("/api/admin/ai-studio/save", "POST", v),
    onSuccess: async (_r, v) => { await qc.invalidateQueries({ queryKey: ["ai-studio"] }); drop(v.key); say.ok("Đã lưu. Video xử lý từ giờ dùng lời dặn mới."); },
    onError: say.fail,
  });
  const unsaved = all.filter(dirty).length;

  return (
    <Page title="Prompt AI" about="Lời dặn AI khi viết caption và bài đăng. Sửa ở đây là video xử lý sau đó dùng ngay, không cần khởi động lại.">
      {q.isPending ? (
        <Card><Loading rows={8} /></Card>
      ) : q.isError || !d || !current ? (
        <Card><Failed error={q.error} retry={() => q.refetch()} /></Card>
      ) : (
        <>
          <div className="grid gap-5 lg:grid-cols-[19rem_minmax(0,1fr)] lg:items-start">
            <Card>
              <nav aria-label="Các lời dặn" className="py-2">
                {groups.map((g) => (
                  <div key={g.title} className="py-1.5">
                    <p className="px-5 pb-1 pt-2 text-[12.5px] font-extrabold uppercase tracking-wide text-muted">{g.title}</p>
                    <ul>
                      {g.items.map((i) => (
                        <li key={i.key}>
                          <button type="button" aria-current={i.key === current.key ? "true" : undefined} onClick={() => f.set({ muc: i.key === all[0].key ? null : i.key })} className={cn("flex min-h-11 w-full items-center justify-between gap-2 px-5 py-2 text-left text-[15px] font-semibold hover:bg-paper", i.key === current.key && "bg-leaf-soft font-extrabold text-leaf-deep hover:bg-leaf-soft")}>
                            <span className="min-w-0 wrap-anywhere">{nameOf(i)}</span>
                            {dirty(i) ? <Badge tone="warn">chưa lưu</Badge> : null}
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </nav>
            </Card>

            <Card>
              <CardHead title={nameOf(current)} hint={NAMES[current.key]?.about} />
              <div className="grid gap-3 px-5 pb-5 pt-4">
                <label htmlFor={areaId} className="flex flex-wrap justify-between gap-2 text-[13.5px] font-bold text-navy-2">
                  Nội dung lời dặn
                  <span className="tnum font-normal text-muted">{num(text.length)} ký tự · mã cài đặt {current.key}</span>
                </label>
                <textarea id={areaId} spellCheck={false} rows={16} value={text} onChange={(e) => setDrafts((m) => ({ ...m, [current.key]: e.target.value }))} className="w-full resize-y rounded-xl border border-line bg-paper px-3.5 py-3 text-[15.5px] leading-relaxed hover:border-leaf" />
                {/\{[a-z_]+\}/.test(current.value) ? <p className="text-[14px] text-muted">Giữ nguyên các chữ trong ngoặc nhọn như {"{title}"}: lúc chạy bot thay chúng bằng dữ liệu thật.</p> : null}
                {text.trim() === "" ? <p className="text-[14px] font-semibold text-warn">Ô đang trống: lưu như vậy thì AI không còn lời dặn nào cho mục này.</p> : null}
                <div className="flex flex-wrap items-center gap-2">
                  <Button busy={save.isPending} disabled={!dirty(current)} onClick={() => save.mutate({ key: current.key, value: text })}><Save size={17} aria-hidden /> Lưu lời dặn này</Button>
                  <Button tone="ghost" disabled={!dirty(current) || save.isPending} onClick={() => drop(current.key)}>Bỏ thay đổi</Button>
                  {unsaved > (dirty(current) ? 1 : 0) ? <span className="text-[14px] text-warn">Còn {num(unsaved - (dirty(current) ? 1 : 0))} mục khác chưa lưu.</span> : null}
                </div>
              </div>
            </Card>
          </div>
          <TestBench personas={d.personas} />
        </>
      )}
    </Page>
  );
}
