import { useId, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Download, Plus, Sparkles, Trash2, Upload } from "lucide-react";
import { get, send } from "@/lib/api";
import { cn } from "@/lib/cn";
import { num, when } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead, FoldCard } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Drawer } from "@/ui/Drawer";
import { Field } from "@/ui/Field";
import { Pager } from "@/ui/Pager";
import { Pick } from "@/ui/Pick";
import { SearchBox } from "@/ui/SearchBox";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tile } from "@/ui/Tile";
import { Toggle } from "@/ui/Toggle";
import { say } from "@/ui/toast";

const API = "/compliance";
const PAGE = 20;
type Keyword = { id: number; keyword: string; category: string; severity: "VIOLATION" | "WARNING"; source: string | null; is_active: boolean };
type Category = { category: string; total: number; active: number; label: string };
type Allowed = { id: number; phrase: string; reason: string | null; is_active: boolean; created_at: number | null };
type Analytics = { total_keywords: number; total_violations: number; blocked_today: number; rewritten_count: number; top_keywords: { keyword?: string; evidence?: string; count: number }[] };
type Found = { category: string; severity: string; evidence: string; suggestion?: string | null };
type Violation = { id: number; job_id: number | null; content_type: string | null; original_content: string | null; rewritten_content: string | null; violations_found: Found[]; action_taken: string | null; checked_at: number | null };
type Violations = { violations: Violation[]; total: number; page: number };
type Check = { status: string; violations: Found[]; violation_count: number; warning_count: number };
type Suggestion = { keyword: string; category: string; severity: string; reason?: string };

/** Nhóm máy chủ lưu bằng mã tiếng Anh: gọi lại bằng tiếng Việt, mã lạ thì giữ nhãn máy chủ. */
const CATEGORY: Record<string, string> = {
  health: "Sức khoẻ, chữa bệnh", financial: "Tiền bạc, làm giàu", engagement_bait: "Câu tương tác", custom: "Anh tự thêm", urgency: "Hối thúc mua",
  misleading: "Gây hiểu lầm", adult: "Người lớn", gambling: "Cờ bạc", spam: "Spam", discrimination: "Phân biệt", personal_attributes: "Nói về đặc điểm cá nhân",
  before_after: "So sánh trước và sau", weight_loss: "Giảm cân", sensational: "Giật gân",
};
const cat = (code: string, label?: string) => CATEGORY[code] ?? label ?? code.replace(/_/g, " ");
const SEVERITY = [{ value: "VIOLATION", label: "Chặn, không đăng" }, { value: "WARNING", label: "Cho AI viết lại" }];
const sev = (code: string) => (code === "VIOLATION" ? "Chặn, không đăng" : code === "WARNING" ? "Cho AI viết lại" : code === "SAFE" ? "Sạch" : code);
const ACTION: Record<string, { label: string; tone: "danger" | "warn" | "leaf" }> = {
  VIOLATION: { label: "Đã chặn, không đăng", tone: "danger" }, WARNING: { label: "AI đã viết lại", tone: "warn" }, SAFE: { label: "Cho qua", tone: "leaf" },
};
const VIEWS = [{ value: "tu-khoa", label: "Từ khoá cấm" }, { value: "bo-qua", label: "Cụm từ được bỏ qua" }, { value: "thu", label: "Thử một đoạn văn" }, { value: "da-bat", label: "Bài đã bị bắt" }];

function Keywords() {
  const qc = useQueryClient();
  const f = useFilters();
  const q = useQuery({ queryKey: ["banned", "keywords"], queryFn: () => get<Keyword[]>(`${API}/keywords`) });
  const cats = useQuery({ queryKey: ["banned", "categories"], queryFn: () => get<Category[]>(`${API}/categories`) });
  const [word, setWord] = useState("");
  const [group, setGroup] = useState("custom");
  const [level, setLevel] = useState("VIOLATION");
  const [asking, setAsking] = useState<Keyword | null>(null);
  const [ideas, setIdeas] = useState<Suggestion[] | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const done = () => qc.invalidateQueries({ queryKey: ["banned"] });

  const add = useMutation({
    mutationFn: (v: { keyword: string; category: string; severity: string }) => send(`${API}/keywords`, "POST", v),
    onSuccess: (_r, v) => { say.ok(`Đã thêm «${v.keyword}».`); setWord(""); setIdeas((list) => list?.filter((s) => s.keyword !== v.keyword) ?? null); done(); },
    onError: say.fail,
  });
  const flip = useMutation({ mutationFn: (id: number) => send(`${API}/keywords/${id}/toggle`, "PATCH"), onSuccess: done, onError: say.fail });
  const change = useMutation({ mutationFn: (v: { id: number; severity: string }) => send(`${API}/keywords/${v.id}`, "PUT", { severity: v.severity }), onSuccess: () => { say.ok("Đã đổi cách xử lý."); done(); }, onError: say.fail });
  const remove = useMutation({ mutationFn: (id: number) => send(`${API}/keywords/${id}`, "DELETE"), onSuccess: () => { say.ok("Đã xoá từ khoá."); setAsking(null); done(); }, onError: (e) => { setAsking(null); say.fail(e); } });
  const suggest = useMutation({
    mutationFn: () => send<{ suggestions?: Suggestion[]; message?: string }>(`${API}/ai-suggest-keywords`, "POST", {}),
    onSuccess: (r) => { setIdeas(r.suggestions ?? []); if (!r.suggestions?.length) say.ok(r.message ?? "AI chưa có gợi ý nào."); },
    onError: say.fail,
  });
  const upload = useMutation({
    mutationFn: async (picked: File) => {
      const body = new FormData();
      body.append("file", picked);
      const r = await fetch(`${API}/keywords/bulk-import`, { method: "POST", credentials: "same-origin", body });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data?.error ?? `Máy chủ trả lỗi ${r.status}.`);
      return data as { imported: number; skipped: number; errors: string[] };
    },
    onSuccess: (r) => { say.ok(`Đã nhập ${num(r.imported)} từ, bỏ qua ${num(r.skipped)} từ trùng${r.errors.length ? `, ${num(r.errors.length)} dòng lỗi` : ""}.`); done(); },
    onError: say.fail,
  });

  const all = q.data ?? [];
  const only = f.get("nhom");
  const text = f.get("tim").trim().toLowerCase();
  const rows = all.filter((k) => (!only || k.category === only) && (!text || k.keyword.includes(text)));
  const options = [...new Set(["custom", ...(cats.data ?? []).map((c) => c.category)])].map((c) => ({ value: c, label: cat(c, cats.data?.find((x) => x.category === c)?.label) }));

  return (
    <>
      <FoldCard title="Thêm từ khoá cấm" hint="Bài đăng có từ này sẽ bị chặn hoặc được AI viết lại trước khi đăng, tuỳ cách xử lý anh chọn.">
        <form className="grid gap-3 px-5 pb-5 pt-4 lg:grid-cols-[minmax(0,1fr)_14rem_auto_auto] lg:items-end" onSubmit={(e) => { e.preventDefault(); if (word.trim()) add.mutate({ keyword: word.trim(), category: group, severity: level }); }}>
          <Field label="Từ hoặc cụm từ" placeholder="Ví dụ: cam kết khỏi bệnh" value={word} onChange={(e) => setWord(e.target.value)} />
          <Pick label="Nhóm" value={group} onChange={(v) => setGroup(v || "custom")} options={options} />
          <Segments label="Cách xử lý" value={level} onChange={(v) => setLevel(v || "VIOLATION")} items={SEVERITY} />
          <Button type="submit" busy={add.isPending} disabled={!word.trim()}><Plus size={17} aria-hidden /> Thêm</Button>
        </form>
        <div className="flex flex-wrap items-center gap-2 border-t border-line bg-paper px-5 py-3">
          <Button size="sm" tone="soft" busy={suggest.isPending} onClick={() => suggest.mutate()}><Sparkles size={16} aria-hidden /> Nhờ AI gợi ý từ bài đã bị bắt</Button>
          <Button size="sm" tone="soft" busy={upload.isPending} onClick={() => file.current?.click()}><Upload size={16} aria-hidden /> Nhập từ file CSV</Button>
          <input ref={file} type="file" accept=".csv,text/csv" className="sr-only" aria-label="Chọn file CSV từ khoá" tabIndex={-1} onChange={(e) => { const picked = e.target.files?.[0]; if (picked) upload.mutate(picked); e.target.value = ""; }} />
          <a href={`${API}/keywords/sample-csv`} className="inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3 text-[14px] font-bold text-water hover:bg-water-soft"><Download size={16} aria-hidden /> File mẫu</a>
          <a href={`${API}/export-keywords`} className="inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3 text-[14px] font-bold text-water hover:bg-water-soft"><Download size={16} aria-hidden /> Tải cả danh sách</a>
          <span className="text-[13.5px] text-muted">Gợi ý AI gọi AI thật một lần, đọc các bài bị bắt trong 30 ngày.</span>
        </div>
        {ideas?.length ? (
          <ul className="border-t border-line">
            {ideas.map((s) => (
              <li key={s.keyword} className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-2.5 last:border-b-0">
                <span className="min-w-0 text-[14.5px] wrap-anywhere"><b>{s.keyword}</b> · {cat(s.category)} · {sev(s.severity)}{s.reason ? <span className="block text-[13.5px] text-muted">{s.reason}</span> : null}</span>
                <Button size="sm" tone="soft" busy={add.isPending && add.variables?.keyword === s.keyword} onClick={() => add.mutate({ keyword: s.keyword, category: s.category || "custom", severity: s.severity === "WARNING" ? "WARNING" : "VIOLATION" })}><Plus size={15} aria-hidden /> Thêm từ này</Button>
              </li>
            ))}
          </ul>
        ) : null}
      </FoldCard>

      <Card>
        <CardHead title="Danh sách từ khoá" hint="Tắt một từ thì bot thôi bắt từ đó nhưng vẫn giữ trong danh sách." />
        {q.isPending ? <Loading rows={6} /> : q.isError ? <Failed error={q.error} retry={() => q.refetch()} /> : (
          <>
            <div className="flex flex-wrap items-center gap-3 px-5 py-3">
              <Segments label="Lọc theo nhóm" value={only} onChange={(v) => f.set({ nhom: v || null })} items={[{ value: "", label: "Mọi nhóm", count: all.length }, ...(cats.data ?? []).map((c) => ({ value: c.category, label: cat(c.category, c.label), count: c.total }))]} />
              <SearchBox label="Tìm từ khoá" placeholder="Tìm từ khoá" value={f.get("tim")} onSearch={(v) => f.set({ tim: v || null })} />
            </div>
            {rows.length === 0 ? <Empty title="Không có từ khoá nào khớp" /> : (
              <ul>
                {rows.slice((f.page - 1) * PAGE, f.page * PAGE).map((k) => (
                  <li key={k.id} className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line px-5 py-3">
                    <div className="min-w-0 flex-1 basis-56">
                      <p className={cn("text-[15.5px] font-extrabold wrap-anywhere", !k.is_active && "text-muted line-through")}>{k.keyword}</p>
                      <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[13.5px] text-muted">
                        {cat(k.category)} {k.source === "fb_policy" ? <Badge tone="water">theo chính sách Facebook</Badge> : k.source === "manual" ? <Badge tone="quiet">anh thêm</Badge> : null}
                      </p>
                    </div>
                    <Segments label={`Cách xử lý từ «${k.keyword}»`} value={k.severity} onChange={(v) => v && v !== k.severity && change.mutate({ id: k.id, severity: v })} items={SEVERITY} />
                    <Toggle title="Bắt từ này" checked={k.is_active} disabled={flip.isPending && flip.variables === k.id} onChange={() => flip.mutate(k.id)} />
                    {k.source === "fb_policy" ? <span className="w-[76px]" aria-hidden /> : <Button size="sm" tone="ghost" onClick={() => setAsking(k)}><Trash2 size={15} aria-hidden /> Xoá</Button>}
                  </li>
                ))}
              </ul>
            )}
            <Pager total={rows.length} pageSize={PAGE} page={f.page} onPage={(p) => f.set({ trang: p })} unit="từ" />
            <p className="border-t border-line bg-paper px-5 py-3 text-[14px] text-muted">Từ «theo chính sách Facebook» không xoá được, chỉ tắt được.</p>
          </>
        )}
      </Card>
      <Confirm open={asking != null} onClose={() => setAsking(null)} title={`Xoá từ «${asking?.keyword ?? ""}»?`} action="Xoá từ khoá" busy={remove.isPending} onConfirm={() => asking && remove.mutate(asking.id)}>
        Bot sẽ thôi bắt từ này. Muốn tạm ngưng thôi thì dùng công tắc «Bắt từ này».
      </Confirm>
    </>
  );
}

function AllowList() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["banned", "allow"], queryFn: () => get<Allowed[]>(`${API}/allowlist`) });
  const [phrase, setPhrase] = useState("");
  const [reason, setReason] = useState("");
  const [asking, setAsking] = useState<Allowed | null>(null);
  const done = () => qc.invalidateQueries({ queryKey: ["banned"] });
  const add = useMutation({ mutationFn: () => send(`${API}/allowlist`, "POST", { phrase: phrase.trim(), reason: reason.trim() }), onSuccess: () => { say.ok(`Đã thêm «${phrase.trim()}».`); setPhrase(""); setReason(""); done(); }, onError: say.fail });
  const remove = useMutation({ mutationFn: (id: number) => send(`${API}/allowlist/${id}`, "DELETE"), onSuccess: () => { say.ok("Đã xoá cụm từ."); setAsking(null); done(); }, onError: (e) => { setAsking(null); say.fail(e); } });
  return (
    <>
      <Card>
        <CardHead title="Cụm từ được bỏ qua" hint="Cụm nằm trong danh sách này thì không bị tính là vi phạm, dù có chứa từ khoá cấm. Ví dụ «trị giá» chứa chữ «trị»." />
        <form className="grid gap-3 px-5 pb-5 pt-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] lg:items-end" onSubmit={(e) => { e.preventDefault(); if (phrase.trim()) add.mutate(); }}>
          <Field label="Cụm từ" value={phrase} onChange={(e) => setPhrase(e.target.value)} />
          <Field label="Vì sao bỏ qua (không bắt buộc)" value={reason} onChange={(e) => setReason(e.target.value)} />
          <Button type="submit" busy={add.isPending} disabled={!phrase.trim()}><Plus size={17} aria-hidden /> Thêm</Button>
        </form>
        {q.isPending ? <Loading rows={4} /> : q.isError ? <Failed error={q.error} retry={() => q.refetch()} /> : q.data.length === 0 ? <Empty title="Chưa có cụm từ nào" /> : (
          <ul>
            {q.data.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-3">
                <span className="min-w-0 wrap-anywhere"><b className="text-[15.5px]">{a.phrase}</b><span className="block text-[13.5px] text-muted">{a.reason || "Không ghi lý do"}{a.created_at ? ` · thêm ${when(a.created_at)}` : ""}</span></span>
                <Button size="sm" tone="ghost" onClick={() => setAsking(a)}><Trash2 size={15} aria-hidden /> Xoá</Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Confirm open={asking != null} onClose={() => setAsking(null)} title={`Xoá cụm «${asking?.phrase ?? ""}»?`} action="Xoá cụm từ" busy={remove.isPending} onConfirm={() => asking && remove.mutate(asking.id)}>
        Sau khi xoá, bài có cụm này sẽ lại bị bắt nếu nó chứa từ khoá cấm.
      </Confirm>
    </>
  );
}

function Findings({ rows }: { rows: Found[] }) {
  return (
    <ul className="space-y-1.5 text-[14.5px]">
      {rows.map((v, i) => (
        <li key={i} className="wrap-anywhere">
          <Badge tone={v.severity === "VIOLATION" ? "danger" : "warn"}>{sev(v.severity)}</Badge> <b>«{v.evidence}»</b> · {cat(v.category)}
          {v.suggestion ? <span className="block text-[13.5px] text-muted">{v.suggestion}</span> : null}
        </li>
      ))}
    </ul>
  );
}

function TryText() {
  const id = useId();
  const [text, setText] = useState("");
  const run = useMutation({ mutationFn: () => send<Check>(`${API}/test-check`, "POST", { content: text }), onError: say.fail });
  const r = run.data;
  return (
    <Card>
      <CardHead title="Thử một đoạn văn" hint="Dán caption vào để xem bot sẽ bắt những từ nào. Chỉ kiểm, không lưu và không gọi AI." />
      <form className="grid gap-3 px-5 pb-5 pt-4" onSubmit={(e) => { e.preventDefault(); if (text.trim()) run.mutate(); }}>
        <label htmlFor={id} className="text-[13.5px] font-bold text-navy-2">Đoạn văn cần kiểm</label>
        <textarea id={id} rows={6} value={text} onChange={(e) => setText(e.target.value)} className="w-full resize-y rounded-xl border border-line bg-paper px-3.5 py-3 text-[16px] hover:border-leaf" />
        <Button type="submit" className="justify-self-start" tone="navy" busy={run.isPending} disabled={!text.trim()}>Kiểm đoạn này</Button>
      </form>
      {r ? (
        <div className={cn("border-t border-line px-5 py-4", r.violations.length === 0 ? "bg-leaf-soft/50" : r.violation_count ? "bg-danger-soft" : "bg-warn-soft")} role="status">
          <p className={cn("mb-2 flex items-center gap-2 font-extrabold", r.violations.length === 0 ? "text-leaf-deep" : r.violation_count ? "text-danger" : "text-warn")}>
            {r.violations.length === 0 ? <CircleCheck size={18} aria-hidden /> : <CircleAlert size={18} aria-hidden />}
            {r.violations.length === 0 ? "Sạch, không dính từ nào" : r.violation_count ? `Sẽ bị chặn: ${num(r.violation_count)} từ chặn${r.warning_count ? `, ${num(r.warning_count)} từ cần viết lại` : ""}` : `AI sẽ viết lại: ${num(r.warning_count)} từ cần sửa`}
          </p>
          <Findings rows={r.violations} />
        </div>
      ) : null}
    </Card>
  );
}

function Caught() {
  const f = useFilters();
  const days = ["7", "30", "90"].includes(f.get("ngay")) ? f.get("ngay") : "30";
  const q = useQuery({ queryKey: ["banned", "caught", days, f.page], queryFn: () => get<Violations>(`${API}/violations?days=${days}&page=${f.page}&limit=${PAGE}`) });
  const [open, setOpen] = useState<Violation | null>(null);
  return (
    <>
      <Card>
        <CardHead title="Bài đã bị bắt" hint="Mỗi lần bot kiểm một bài và thấy từ khoá cấm." />
        <div className="flex flex-wrap items-center gap-3 px-5 py-3">
          <Segments label="Khoảng thời gian" value={days} onChange={(v) => f.set({ ngay: !v || v === "30" ? null : v })} items={[{ value: "7", label: "7 ngày" }, { value: "30", label: "30 ngày" }, { value: "90", label: "90 ngày" }]} />
          <a href={`${API}/export-violations?days=${days}`} className="inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3 text-[14px] font-bold text-water hover:bg-water-soft"><Download size={16} aria-hidden /> Tải danh sách này</a>
        </div>
        {q.isPending ? <Loading rows={5} /> : q.isError ? <Failed error={q.error} retry={() => q.refetch()} /> : q.data.violations.length === 0 ? <Empty title={`${days} ngày qua không có bài nào bị bắt`} /> : (
          <>
            <ul>
              {q.data.violations.map((v) => {
                const a = ACTION[v.action_taken ?? ""] ?? { label: v.action_taken ?? "Không rõ", tone: "warn" as const };
                return (
                  <li key={v.id} className="border-t border-line">
                    <button type="button" onClick={() => setOpen(v)} className="block w-full px-5 py-3 text-left hover:bg-paper">
                      <span className="flex flex-wrap items-center gap-2 text-[13.5px] text-muted"><Badge tone={a.tone}>{a.label}</Badge>{when(v.checked_at)}{v.job_id ? ` · bài #${v.job_id}` : ""}</span>
                      <span className="mt-1 line-clamp-2 block text-[14.5px] wrap-anywhere">{v.original_content}</span>
                      <span className="mt-1 block text-[13.5px] font-bold">Dính: {v.violations_found.map((x) => `«${x.evidence}»`).join(", ") || "không ghi"}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
            <Pager total={q.data.total} pageSize={PAGE} page={q.data.page} onPage={(p) => f.set({ trang: p })} unit="lần" />
          </>
        )}
      </Card>
      <Drawer open={open != null} onClose={() => setOpen(null)} title={open ? `Lần kiểm #${open.id}` : "Lần kiểm"}>
        {open ? (
          <div className="grid gap-4">
            <p className="text-[14px] text-muted">{when(open.checked_at)}{open.job_id ? ` · bài #${open.job_id}` : ""} · {(ACTION[open.action_taken ?? ""] ?? { label: open.action_taken ?? "không rõ" }).label.toLowerCase()}</p>
            <section><h3 className="mb-2 text-[15px] font-extrabold">Từ bị bắt</h3><Findings rows={open.violations_found} /></section>
            <section><h3 className="mb-2 text-[15px] font-extrabold">Bài gốc</h3><p className="whitespace-pre-line rounded-xl bg-paper px-4 py-3 text-[14.5px] wrap-anywhere">{open.original_content}</p></section>
            {open.rewritten_content ? <section><h3 className="mb-2 text-[15px] font-extrabold">Bài AI viết lại</h3><p className="whitespace-pre-line rounded-xl bg-leaf-soft/50 px-4 py-3 text-[14.5px] wrap-anywhere">{open.rewritten_content}</p></section> : null}
          </div>
        ) : null}
      </Drawer>
    </>
  );
}

export function BannedWords() {
  const f = useFilters();
  const view = VIEWS.some((v) => v.value === f.get("xem")) ? f.get("xem") : "tu-khoa";
  const stats = useQuery({ queryKey: ["banned", "stats"], queryFn: () => get<Analytics>(`${API}/analytics?days=30`) });
  const kw = useQuery({ queryKey: ["banned", "keywords"], queryFn: () => get<Keyword[]>(`${API}/keywords`) });
  const allow = useQuery({ queryKey: ["banned", "allow"], queryFn: () => get<Allowed[]>(`${API}/allowlist`) });
  const s = stats.data;
  return (
    <Page title="Từ khoá cấm" about="Trước khi đăng, bot soi từng bài: gặp từ bị cấm thì chặn hẳn hoặc cho AI viết lại. Ở đây anh quản danh sách từ, cụm được bỏ qua, và xem bài nào đã bị bắt.">
      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        <Tile label="Từ khoá đang bắt" value={kw.data ? num(kw.data.filter((k) => k.is_active).length) : "…"} note={kw.data ? `trên ${num(kw.data.length)} từ trong danh sách` : undefined} />
        <Tile label="Cụm từ được bỏ qua" value={allow.data ? num(allow.data.length) : "…"} />
        <Tile label="Bài bị chặn hôm nay" value={s ? num(s.blocked_today) : "…"} />
        <Tile label="Lần bắt được trong 30 ngày" value={s ? num(s.total_violations) : "…"} note={s ? `AI viết lại ${num(s.rewritten_count)} lần` : undefined} />
      </div>
      <Segments label="Chọn phần xem" items={VIEWS} value={view} onChange={(v) => f.set({ xem: !v || v === "tu-khoa" ? null : v, nhom: null, tim: null, ngay: null })} />
      {view === "tu-khoa" ? <Keywords /> : view === "bo-qua" ? <AllowList /> : view === "thu" ? <TryText /> : <Caught />}
    </Page>
  );
}
