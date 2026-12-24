import { toLogin } from "@/lib/returnPath";
import { useCallback, useId, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Switch } from "@ark-ui/react/switch";
import { PlugZap, Save, Undo2 } from "lucide-react";
import { get, send } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Pick } from "@/ui/Pick";
import { SearchBox } from "@/ui/SearchBox";
import { Empty, Failed, Loading } from "@/ui/States";
import { say } from "@/ui/toast";

type Kind = "string" | "integer" | "float" | "boolean" | "url" | "secret" | "duration_s" | "duration_ms" | "minutes";
type Meta = {
  key: string;
  label: string;
  description?: string;
  section: string;
  sectionLabel?: string;
  type: Kind;
  unit?: string | null;
  placeholder?: string;
  defaultValue: unknown;
  secret?: boolean;
  envLocked?: boolean;
  restartRequired?: boolean;
  validationRules?: { min?: number; max?: number };
  testAction?: { id: string; label: string } | null;
};
type Values = { values: Record<string, unknown>; sources?: Record<string, "default" | "database" | "environment">; secrets?: Record<string, { hasValue: boolean }> };
type Saved = { updated: string[]; errors?: Record<string, string> | null };
type Draft = Record<string, string | boolean>;

const NUMERIC: Kind[] = ["integer", "float", "duration_s", "duration_ms", "minutes"];
const UNIT: Record<string, string> = { duration_s: "giây", duration_ms: "mili giây", minutes: "phút", s: "giây", ms: "mili giây", min: "phút" };

const isNumber = (m: Meta) => NUMERIC.includes(m.type);
const isSecret = (m: Meta) => m.secret || m.type === "secret";
/** Giá trị gốc ở dạng ô nhập dùng được. */
const shown = (m: Meta, raw: unknown): string | boolean => (m.type === "boolean" ? Boolean(raw) : raw == null ? "" : String(raw));
const unitOf = (m: Meta) => (m.unit ? (UNIT[m.unit] ?? m.unit) : (UNIT[m.type] ?? ""));

function fold(text: string) {
  return text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/gi, "d").toLowerCase();
}

function Row({ m, value, original, source, hasSecret, error, onChange }: { m: Meta; value: string | boolean; original: string | boolean; source?: string; hasSecret: boolean; error?: string; onChange: (v: string | boolean) => void }) {
  const id = useId();
  const [test, setTest] = useState<{ ok: boolean; text: string } | null>(null);
  const [testing, setTesting] = useState(false);
  const secret = isSecret(m);
  const dirty = secret ? value !== "" : value !== original;
  const unit = unitOf(m);
  const text = typeof value === "string" ? value : "";
  const long = !secret && !isNumber(m) && m.type !== "boolean" && (text.length > 70 || text.includes("\n"));
  const fallback = shown(m, m.defaultValue);
  const box = cn("min-h-11 w-full rounded-xl border bg-paper px-3.5 text-[16px] hover:border-leaf disabled:opacity-60", error ? "border-danger" : dirty ? "border-leaf" : "border-line");

  async function runTest() {
    if (!m.testAction) return;
    setTesting(true);
    try {
      const r = await send<{ ok: boolean; latencyMs?: number; message?: string }>(`/api/settings/test/${encodeURIComponent(m.testAction.id)}`, "POST", { overrides: { [m.key]: value } });
      setTest({ ok: r.ok, text: r.ok ? `Nối được${r.latencyMs != null ? `, mất ${r.latencyMs} mili giây` : ""}.` : `Không nối được: ${r.message ?? "không rõ lý do"}` });
    } catch (e) {
      setTest({ ok: false, text: e instanceof Error ? e.message : "Không thử được." });
    } finally {
      setTesting(false);
    }
  }

  return (
    <li className="grid gap-x-6 gap-y-2.5 border-t border-line px-5 py-4 first:border-t-0 lg:grid-cols-[minmax(0,1fr)_minmax(0,340px)] lg:items-start">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor={id} className="text-[15.5px] font-extrabold">{m.label}</label>
          {dirty ? <Badge tone="leaf">Chưa lưu</Badge> : null}
          {m.restartRequired ? <Badge tone="warn">Đổi xong phải khởi động lại</Badge> : null}
          {m.envLocked ? <Badge>Khoá trong file .env</Badge> : source === "environment" ? <Badge tone="water">Đang lấy từ file .env</Badge> : null}
        </div>
        {m.description ? <p className="mt-1 text-[14px] text-muted">{m.description}</p> : null}
        <p className="mt-1 font-mono text-[12.5px] text-[#6c897e] wrap-anywhere">{m.key}</p>
      </div>

      <div className="min-w-0">
        {m.type === "boolean" ? (
          <Switch.Root ids={{ hiddenInput: id }} checked={Boolean(value)} disabled={m.envLocked} onCheckedChange={(d) => onChange(d.checked)} className="flex min-h-11 cursor-pointer items-center gap-3">
            <Switch.Control className="flex h-7 w-12 items-center rounded-full bg-[#b9d3c6] p-0.5 transition-colors data-[state=checked]:bg-leaf">
              <Switch.Thumb className="h-6 w-6 rounded-full bg-white shadow transition-transform data-[state=checked]:translate-x-5" />
            </Switch.Control>
            <span className="text-[15px] font-bold">{value ? "Đang bật" : "Đang tắt"}</span>
            <Switch.HiddenInput />
          </Switch.Root>
        ) : long ? (
          <textarea id={id} rows={Math.min(8, Math.max(3, Math.ceil(text.length / 60)))} value={text} disabled={m.envLocked} onChange={(e) => onChange(e.target.value)} className={cn(box, "py-2.5 leading-snug")} aria-invalid={error ? true : undefined} />
        ) : (
          <div className="flex items-center gap-2.5">
            <input
              id={id}
              type={secret ? "password" : isNumber(m) ? "number" : "text"}
              inputMode={isNumber(m) ? (m.type === "float" ? "decimal" : "numeric") : m.type === "url" ? "url" : undefined}
              step={m.type === "float" ? "any" : undefined}
              min={m.validationRules?.min}
              max={m.validationRules?.max}
              value={text}
              disabled={m.envLocked}
              autoComplete="off"
              placeholder={secret ? (hasSecret ? "Đã có. Nhập giá trị mới để thay" : "Chưa có, dán vào đây") : m.placeholder || undefined}
              onChange={(e) => onChange(e.target.value)}
              className={cn(box, isNumber(m) && "tnum max-w-[180px]")}
              aria-invalid={error ? true : undefined}
            />
            {unit ? <span className="shrink-0 text-[14px] font-semibold text-muted">{unit}</span> : null}
          </div>
        )}

        {error ? <p className="mt-1.5 text-[13.5px] font-semibold text-danger wrap-anywhere" role="alert">{error}</p> : null}
        {!secret && original !== fallback ? (
          <p className="mt-1.5 text-[13px] text-muted wrap-anywhere">
            Mặc định: {typeof fallback === "boolean" ? (fallback ? "bật" : "tắt") : fallback === "" ? "để trống" : fallback.length > 90 ? `${fallback.slice(0, 90)}…` : fallback}
            {m.envLocked ? null : (
              <button type="button" onClick={() => onChange(fallback)} className="ml-2 font-bold text-water hover:underline">
                Dùng lại mặc định
              </button>
            )}
          </p>
        ) : null}
        {m.testAction ? (
          <div className="mt-2 flex flex-wrap items-center gap-2.5">
            <Button tone="soft" size="sm" busy={testing} onClick={runTest}>
              <PlugZap size={15} aria-hidden /> Thử kết nối
            </Button>
            {test ? <span className={cn("text-[13.5px] font-semibold wrap-anywhere", test.ok ? "text-leaf-deep" : "text-danger")}>{test.text}</span> : null}
          </div>
        ) : null}
      </div>
    </li>
  );
}

export function Settings() {
  const f = useFilters();
  const qc = useQueryClient();
  const schema = useQuery({ queryKey: ["settings-schema"], queryFn: () => get<{ fields: Meta[] }>("/api/settings/metadata"), staleTime: 300_000 });
  // Không tự tải lại khi quay về tab: đang gõ dở mà giá trị gốc đổi dưới tay thì rối.
  const values = useQuery({ queryKey: ["settings-values"], queryFn: () => get<Values>("/api/settings/values"), refetchOnWindowFocus: false });
  const [draft, setDraft] = useState<Draft>({});
  const [errors, setErrors] = useState<Record<string, string>>({});

  const fields = schema.data?.fields ?? [];
  const byKey = useMemo(() => new Map(fields.map((m) => [m.key, m])), [fields]);
  const sections = useMemo(() => {
    const seen = new Map<string, { id: string; label: string; fields: Meta[] }>();
    for (const m of fields) {
      if (!seen.has(m.section)) seen.set(m.section, { id: m.section, label: m.sectionLabel || m.section, fields: [] });
      seen.get(m.section)!.fields.push(m);
    }
    return [...seen.values()].sort((a, b) => a.label.localeCompare(b.label, "vi"));
  }, [fields]);

  const original = useCallback((m: Meta) => (isSecret(m) ? "" : shown(m, values.data?.values[m.key])), [values.data]);
  const dirtyKeys = Object.keys(draft).filter((k) => {
    const m = byKey.get(k);
    return m && draft[k] !== original(m);
  });
  const dirtyIn = (id: string) => dirtyKeys.filter((k) => byKey.get(k)?.section === id).length;

  const text = f.get("tim");
  const needle = fold(text);
  const current = sections.find((s) => s.id === f.get("nhom")) ?? sections[0];
  const visible = needle
    ? sections.map((s) => ({ ...s, fields: s.fields.filter((m) => fold(`${m.label} ${m.description ?? ""} ${m.key} ${s.label}`).includes(needle)) })).filter((s) => s.fields.length)
    : current ? [current] : [];

  function change(m: Meta, v: string | boolean) {
    setDraft((d) => ({ ...d, [m.key]: v }));
    setErrors((e) => (e[m.key] ? { ...e, [m.key]: "" } : e));
  }

  const save = useMutation({
    mutationFn: async () => {
      const bySection = new Map<string, Record<string, unknown>>();
      const problems: Record<string, string> = {};
      for (const key of dirtyKeys) {
        const m = byKey.get(key)!;
        const v = draft[key];
        if (isNumber(m)) {
          const n = Number(v);
          if (v === "" || !Number.isFinite(n) || (m.type !== "float" && !Number.isInteger(n))) {
            problems[key] = m.type === "float" ? "Cần nhập một con số." : "Cần nhập một số nguyên.";
            continue;
          }
          const { min, max } = m.validationRules ?? {};
          if (min != null && n < min) { problems[key] = `Nhỏ nhất là ${min}.`; continue; }
          if (max != null && n > max) { problems[key] = `Lớn nhất là ${max}.`; continue; }
        }
        const body = bySection.get(m.section) ?? {};
        body[key] = isNumber(m) ? Number(v) : typeof v === "string" ? v.trim() : v;
        bySection.set(m.section, body);
      }
      const done: string[] = [];
      for (const [section, body] of bySection) {
        const r = await fetch(`/api/settings/sections/${encodeURIComponent(section)}`, { method: "PATCH", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
        if (r.status === 401) { toLogin(); throw new Error("Phiên đăng nhập đã hết."); }
        const out = (await r.json().catch(() => ({}))) as Saved;
        done.push(...(out.updated ?? []));
        Object.assign(problems, out.errors ?? {});
        if (!r.ok && !out.errors) throw new Error(`Máy chủ trả lỗi ${r.status} khi lưu.`);
      }
      return { done, problems };
    },
    onSuccess: async ({ done, problems }) => {
      await qc.invalidateQueries({ queryKey: ["settings-values"] });
      setDraft((d) => Object.fromEntries(Object.entries(d).filter(([k]) => !done.includes(k))));
      setErrors(problems);
      const bad = Object.keys(problems).length;
      const restart = done.some((k) => byKey.get(k)?.restartRequired);
      if (done.length) say.ok(`Đã lưu ${done.length} thông số.${restart ? " Có thông số cần khởi động lại dịch vụ mới có hiệu lực." : ""}`);
      if (bad) say.fail(new Error(`${bad} thông số chưa lưu được, xem dòng báo đỏ bên dưới từng ô.`));
    },
    onError: say.fail,
  });

  const onSearch = useCallback((v: string) => f.set({ tim: v }), [f.set]);
  const loading = schema.isPending || values.isPending;
  const failed = schema.error ?? values.error;

  return (
    <Page title="Cài đặt" about="Các thông số vận hành của tool. Đổi xong bấm «Lưu» ở thanh cuối trang.">
      {loading ? (
        <Card><Loading rows={8} /></Card>
      ) : failed ? (
        <Card><Failed error={failed} retry={() => { schema.refetch(); values.refetch(); }} /></Card>
      ) : (
        <div className="grid gap-5 lg:grid-cols-[250px_minmax(0,1fr)] lg:items-start">
          <div className="space-y-3 lg:sticky lg:top-6">
            <SearchBox label="Tìm thông số" placeholder="Tìm trong mọi nhóm" value={text} onSearch={onSearch} wrapClass="w-full" />
            <Pick label="Nhóm cài đặt" hideLabel className="lg:hidden" options={sections.map((s) => ({ value: s.id, label: s.label, hint: `${s.fields.length} thông số` }))} value={current?.id ?? ""} onChange={(v) => v && f.set({ nhom: v, tim: null })} />
            <nav aria-label="Nhóm cài đặt" className="hidden rounded-2xl border border-line bg-card p-2 shadow-card lg:block">
              <ul className="space-y-0.5">
                {sections.map((s) => {
                  const on = !needle && s.id === current?.id;
                  const changed = dirtyIn(s.id);
                  return (
                    <li key={s.id}>
                      <button type="button" onClick={() => f.set({ nhom: s.id, tim: null })} aria-current={on ? "true" : undefined} className={cn("flex min-h-10 w-full items-center justify-between gap-2 rounded-xl px-3 py-1.5 text-left text-[14.5px] font-semibold", on ? "bg-navy text-white" : "text-navy-2 hover:bg-soft")}>
                        <span className="min-w-0">{s.label}</span>
                        {changed ? <span className="tnum shrink-0 rounded-full bg-leaf px-2 text-[12.5px] font-bold text-white" aria-label={`${changed} thay đổi chưa lưu`}>{changed}</span> : <span className={cn("tnum shrink-0 text-[12.5px]", on ? "text-[#b9d9cd]" : "text-muted")}>{s.fields.length}</span>}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </nav>
          </div>

          <div className="min-w-0 space-y-5 pb-24">
            {visible.length === 0 ? (
              <Card><Empty title="Không có thông số nào khớp">Thử chữ khác, hoặc xoá ô tìm để xem theo nhóm.</Empty></Card>
            ) : (
              visible.map((s) => (
                <Card key={s.id}>
                  <CardHead title={s.label} hint={needle ? `${s.fields.length} thông số khớp «${text}»` : `${s.fields.length} thông số`} />
                  <ul>
                    {s.fields.map((m) => (
                      <Row key={m.key} m={m} value={draft[m.key] ?? original(m)} original={original(m)} source={values.data?.sources?.[m.key]} hasSecret={Boolean(values.data?.secrets?.[m.key]?.hasValue)} error={errors[m.key] || undefined} onChange={(v) => change(m, v)} />
                    ))}
                  </ul>
                </Card>
              ))
            )}
          </div>
        </div>
      )}

      {dirtyKeys.length ? (
        <div className="fixed inset-x-0 bottom-[var(--tab)] z-30 border-t border-navy-2 bg-navy px-4 py-3 lg:left-[272px]" role="region" aria-label="Thay đổi chưa lưu">
          <div className="mx-auto flex max-w-[1180px] flex-wrap items-center justify-between gap-3">
            <p className="font-bold text-white">{dirtyKeys.length} thay đổi chưa lưu</p>
            <div className="flex gap-2">
              <Button tone="ghost" className="!text-[#d6ebe2] hover:!bg-navy-2" onClick={() => { setDraft({}); setErrors({}); }} disabled={save.isPending}>
                <Undo2 size={17} aria-hidden /> Bỏ thay đổi
              </Button>
              <Button onClick={() => save.mutate()} busy={save.isPending}>
                <Save size={17} aria-hidden /> Lưu {dirtyKeys.length} thay đổi
              </Button>
            </div>
          </div>
        </div>
      ) : null}
    </Page>
  );
}
