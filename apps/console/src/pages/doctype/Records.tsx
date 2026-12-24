import { useCallback, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { ApiError } from "@/lib/api";
import { when } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Area } from "@/ui/Area";
import { Button } from "@/ui/Button";
import { Card } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Field } from "@/ui/Field";
import { Pager } from "@/ui/Pager";
import { Pick } from "@/ui/Pick";
import { SearchBox } from "@/ui/SearchBox";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tick } from "@/ui/Tick";
import { say } from "@/ui/toast";
import { api, shown, type Data, type DocField, type DocType } from "./api";
import { Back, LINK } from "./Types";

export function DocRecords() {
  const type = useParams().name!;
  const f = useFilters();
  const text = f.get("tim");
  const q = useQuery({ queryKey: ["loai", type, "ban-ghi", text, f.page], queryFn: () => api.records(type, text, f.page), placeholderData: keepPreviousData });
  const onSearch = useCallback((v: string) => f.set({ tim: v }), [f.set]);
  const d = q.data?.doctype;
  const cols = d ? (d.fields.some((x) => x.in_list_view) ? d.fields.filter((x) => x.in_list_view) : d.fields.slice(0, 3)).filter((x) => x.fieldname !== d.title_field) : [];
  return (
    <Page title={d?.label ?? type} about={d?.description || "Các bản ghi đã nhập."} action={<div className="flex flex-wrap gap-2"><Back to="/loai-du-lieu">Mọi loại</Back><Link to={`/loai-du-lieu/${type}/ban-ghi/them`} className={`${LINK} bg-leaf text-white hover:bg-leaf-deep`}><Plus size={17} aria-hidden /> Thêm bản ghi</Link></div>}>
      <Card>
        <div className="border-b border-line px-5 py-4"><SearchBox label="Tìm bản ghi" placeholder="Tìm bản ghi" value={text} onSearch={onSearch} /></div>
        {q.isPending ? <Loading /> : q.isError ? <Failed error={q.error} retry={() => q.refetch()} /> : q.data.records.length === 0 ? <Empty title={text ? "Không có bản ghi nào khớp" : "Chưa có bản ghi nào"} /> : (<>
          <ul>{q.data.records.map((r) => (
            <li key={r.name} className="border-t border-line first:border-t-0">
              <Link to={`/loai-du-lieu/${type}/ban-ghi/${encodeURIComponent(r.name)}`} className="block px-5 py-3 hover:bg-soft">
                <span className="flex flex-wrap justify-between gap-x-3"><b className="text-[15.5px] text-water wrap-anywhere">{r.title ?? r.name}</b><span className="text-[13px] text-muted">sửa {when(r.modified_at)}</span></span>
                <span className="mt-0.5 block text-[13.5px] text-muted wrap-anywhere">{cols.map((c) => `${c.label}: ${shown(c, r.data[c.fieldname])}`).join(" · ")}</span>
              </Link>
            </li>
          ))}</ul>
          <Pager total={q.data.total} pageSize={50} page={f.page} onPage={(p) => f.set({ trang: p })} unit="bản ghi" />
        </>)}
      </Card>
    </Page>
  );
}

function Input({ field, value, onChange, label }: { field: DocField; value: unknown; onChange: (v: unknown) => void; label: string }) {
  const link = useQuery({ queryKey: ["loai", String(field.options), "lua-chon"], queryFn: () => api.options(String(field.options)), enabled: field.fieldtype === "link" });
  const common = { label, disabled: !!field.read_only };
  const text = value == null ? "" : String(value);
  const pick = (options: { value: string; label: string }[]) => <Pick {...common} value={text || "-"} onChange={(v) => onChange(v === "-" ? null : v)} options={[{ value: "-", label: "Để trống" }, ...options]} />;
  switch (field.fieldtype) {
    case "check": return <Tick checked={!!value} disabled={common.disabled} onChange={onChange}>{label}</Tick>;
    case "text": return <Area {...common} value={text} onChange={(e) => onChange(e.target.value)} />;
    case "json": return <Area {...common} mono defaultValue={value == null ? "" : typeof value === "string" ? value : JSON.stringify(value, null, 2)} onBlur={(e) => onChange(e.target.value)} />;
    case "select": return pick((Array.isArray(field.options) ? field.options : []).map((o) => ({ value: o, label: o })));
    case "link": return pick((link.data?.options ?? []).map((o) => ({ value: o.name, label: o.title === o.name ? o.name : `${o.title} (${o.name})` })));
    case "int": case "float": return <Field {...common} type="number" step={field.fieldtype === "int" ? 1 : "any"} value={text} onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)} />;
    case "date": return <Field {...common} type="date" value={text} onChange={(e) => onChange(e.target.value || null)} />;
    case "datetime": return <Field {...common} type="datetime-local" value={text.slice(0, 16)} onChange={(e) => onChange(e.target.value || null)} />;
    default: return <Field {...common} value={text} onChange={(e) => onChange(e.target.value)} />;
  }
}

const Wrong = ({ text }: { text?: string }) => (text ? <p className="mt-1 text-[13.5px] font-bold text-danger" role="alert">{text}</p> : null);

function ChildRows({ field, rows, errors, onChange }: { field: DocField; rows: Data[]; errors: Record<string, string>; onChange: (r: Data[]) => void }) {
  const child = useQuery({ queryKey: ["loai", String(field.options)], queryFn: () => api.type(String(field.options)) });
  const cols = child.data?.fields ?? [];
  return (
    <fieldset className="rounded-xl border border-line p-4">
      <legend className="px-1 text-[13.5px] font-bold text-navy-2">{field.label}{field.required ? " (bắt buộc)" : ""}</legend>
      <ul className="space-y-4">{rows.map((row, i) => (
        <li key={i} className="flex items-start gap-2 border-b border-line pb-4">
          <div className="grid min-w-0 flex-1 gap-3 sm:grid-cols-2">{cols.map((c) => <div key={c.fieldname}><Input field={c} label={c.label} value={row[c.fieldname]} onChange={(v) => onChange(rows.map((r, k) => (k === i ? { ...r, [c.fieldname]: v } : r)))} /><Wrong text={errors[`${field.fieldname}[${i + 1}].${c.fieldname}`]} /></div>)}</div>
          <button type="button" aria-label={`Bỏ dòng ${i + 1}`} onClick={() => onChange(rows.filter((_, k) => k !== i))} className="grid h-11 w-11 place-items-center rounded-lg text-danger hover:bg-danger-soft"><Trash2 size={17} aria-hidden /></button>
        </li>
      ))}</ul>
      <Button className="mt-3" size="sm" tone="soft" disabled={!cols.length} onClick={() => onChange([...rows, Object.fromEntries(cols.map((c) => [c.fieldname, c.default ?? null]))])}><Plus size={15} aria-hidden /> Thêm dòng</Button>
    </fieldset>
  );
}

function RecordForm({ d, start, name }: { d: DocType; start: Data; name?: string }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [data, setData] = useState(start);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [ask, setAsk] = useState(false);
  const base = `/loai-du-lieu/${d.name}/ban-ghi`;
  const save = useMutation({
    // Trường đã bỏ khỏi khai báo vẫn còn trong bản ghi cũ: không gửi lại vì máy chủ từ chối trường lạ.
    mutationFn: () => api.saveRecord(d.name, Object.fromEntries(d.fields.filter((f) => f.fieldname in data).map((f) => [f.fieldname, data[f.fieldname]])), name),
    onSuccess: (r) => { setErrors({}); say.ok("Đã lưu bản ghi."); void qc.invalidateQueries({ queryKey: ["loai"] }); if (!name) nav(`${base}/${encodeURIComponent(r.name)}`, { replace: true }); },
    onError: (e) => { const by = e instanceof ApiError ? e.errors : {}; setErrors(by); say.fail(Object.keys(by).length ? new Error("Có ô chưa đúng, xem dòng chữ đỏ dưới từng ô.") : e); },
  });
  const drop = useMutation({ mutationFn: () => api.dropRecord(d.name, name!), onSuccess: () => { say.ok("Đã xoá bản ghi."); void qc.invalidateQueries({ queryKey: ["loai"] }); nav(base); }, onError: say.fail });
  const set = (k: string, v: unknown) => setData((x) => ({ ...x, [k]: v }));
  return (<>
    <Card><div className="space-y-4 p-5">
      {d.fields.length === 0 ? <p className="text-muted">Loại này chưa có trường nào.</p> : d.fields.map((f) => (
        <div key={f.fieldname}>
          {f.fieldtype === "table" ? <ChildRows field={f} rows={(data[f.fieldname] as Data[]) ?? []} errors={errors} onChange={(r) => set(f.fieldname, r)} />
            : <Input field={f} label={`${f.label}${f.required ? " (bắt buộc)" : ""}`} value={data[f.fieldname]} onChange={(v) => set(f.fieldname, v)} />}
          <Wrong text={errors[f.fieldname]} />
          {f.description ? <p className="mt-1 text-[13px] text-muted">{f.description}</p> : null}
        </div>
      ))}
    </div></Card>
    <div className="flex gap-2">
      <Button busy={save.isPending} disabled={!d.fields.length} onClick={() => save.mutate()}>Lưu bản ghi</Button>
      {name ? <Button tone="danger" busy={drop.isPending} onClick={() => setAsk(true)}>Xoá bản ghi</Button> : null}
    </div>
    <Confirm open={ask} onClose={() => setAsk(false)} title={`Xoá bản ghi «${name}»?`} action="Xoá bản ghi" onConfirm={() => { setAsk(false); drop.mutate(); }}><p>Xoá rồi không lấy lại được từ trang này.</p></Confirm>
  </>);
}

export function DocRecordPage() {
  const { name: type = "", record } = useParams();
  const dt = useQuery({ queryKey: ["loai", type], queryFn: () => api.type(type) });
  const rec = useQuery({ queryKey: ["loai", type, "mot", record], queryFn: () => api.record(type, record!), enabled: !!record });
  const failed = dt.error ?? rec.error;
  return (
    <Page title={record ? rec.data?.title ?? record : `Thêm ${dt.data?.label ?? "bản ghi"}`} action={<Back to={`/loai-du-lieu/${type}/ban-ghi`}>Danh sách</Back>}>
      {failed ? <Card><Failed error={failed} /></Card> : !dt.data || (record && !rec.data) ? <Card><Loading rows={6} /></Card>
        : <RecordForm key={record ?? "moi"} d={dt.data} name={record} start={rec.data?.data ?? Object.fromEntries(dt.data.fields.map((f) => [f.fieldname, f.fieldtype === "table" ? [] : f.default ?? null]))} />}
    </Page>
  );
}
