import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowLeft, ArrowUp, Plus, Trash2 } from "lucide-react";
import { num } from "@/lib/time";
import { Page } from "@/shell/Page";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Field } from "@/ui/Field";
import { Pick } from "@/ui/Pick";
import { Empty, Failed, Loading } from "@/ui/States";
import { Tick } from "@/ui/Tick";
import { say } from "@/ui/toast";
import { api, TYPE, type DocField, type DocType, type FieldType } from "./api";

export const LINK = "inline-flex min-h-11 items-center justify-center gap-2 rounded-xl px-4 text-[15px] font-bold";
export const Back = ({ to, children }: { to: string; children: string }) => <Link to={to} className={`${LINK} text-water hover:bg-water-soft`}><ArrowLeft size={17} aria-hidden /> {children}</Link>;

export function DocTypes() {
  const q = useQuery({ queryKey: ["loai"], queryFn: api.types });
  const rows = q.data?.doctypes ?? [];
  return (
    <Page title="Loại dữ liệu" about="Tự khai báo loại bản ghi riêng, ví dụ thư viện câu mở đầu, kiểu caption, rồi nhập bản ghi. Không cần sửa code." action={<Link to="/loai-du-lieu/tao-moi" className={`${LINK} bg-leaf text-white hover:bg-leaf-deep`}><Plus size={17} aria-hidden /> Tạo loại mới</Link>}>
      <Card>
        {q.isPending ? <Loading /> : q.isError ? <Failed error={q.error} retry={() => q.refetch()} /> : rows.length === 0 ? <Empty title="Chưa có loại dữ liệu nào">Bấm «Tạo loại mới» để khai báo loại đầu tiên.</Empty> : (
          <ul>{rows.map((d) => (
            <li key={d.name} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line px-5 py-3 first:border-t-0">
              <div className="min-w-0 flex-1 basis-56">
                <p className="flex flex-wrap items-center gap-2 text-[15.5px] font-extrabold">{d.label} {d.is_child ? <Badge>Bảng con</Badge> : null}</p>
                <p className="text-[13.5px] text-muted wrap-anywhere">{[d.name, d.module, `${d.fields.length} trường`, d.is_child ? "" : `${num(d.records ?? 0)} bản ghi`].filter(Boolean).join(" · ")}</p>
              </div>
              {!d.is_child ? <Link to={`/loai-du-lieu/${d.name}/ban-ghi`} className={`${LINK} bg-leaf-soft text-leaf-deep hover:bg-soft`}>Xem bản ghi</Link> : null}
              <Link to={`/loai-du-lieu/${d.name}`} className={`${LINK} text-navy-2 hover:bg-soft`}>Sửa khai báo</Link>
            </li>
          ))}</ul>
        )}
      </Card>
    </Page>
  );
}

const BLANK: DocType = { name: "", label: "", module: "", description: "", fields: [{ fieldname: "", label: "", fieldtype: "data" }], is_child: false, title_field: null, naming: "autoincrement" };

function FieldRow({ f, i, total, targets, set, move, drop }: { f: DocField; i: number; total: number; targets: DocType[]; set: (p: Partial<DocField>) => void; move: (d: number) => void; drop: () => void }) {
  const icon = "grid h-10 w-10 place-items-center rounded-lg text-navy-2 hover:bg-soft disabled:opacity-35";
  const linked = f.fieldtype === "link" || f.fieldtype === "table";
  return (
    <li className="space-y-3 border-t border-line px-5 py-4 first:border-t-0">
      <div className="flex items-center justify-between"><p className="text-[14px] font-extrabold">Trường {i + 1}</p>
        <div className="flex">
          <button type="button" className={icon} disabled={i === 0} onClick={() => move(-1)} aria-label={`Đưa trường ${i + 1} lên`}><ArrowUp size={17} aria-hidden /></button>
          <button type="button" className={icon} disabled={i === total - 1} onClick={() => move(1)} aria-label={`Đưa trường ${i + 1} xuống`}><ArrowDown size={17} aria-hidden /></button>
          <button type="button" className={`${icon} !text-danger`} onClick={drop} aria-label={`Bỏ trường ${i + 1}`}><Trash2 size={17} aria-hidden /></button>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <Field label="Mã trường" placeholder="cau_mo_dau" value={f.fieldname} onChange={(e) => set({ fieldname: e.target.value.trim() })} />
        <Field label="Tên hiển thị" value={f.label} placeholder={f.fieldname} onChange={(e) => set({ label: e.target.value })} />
        <Pick label="Kiểu" value={f.fieldtype} onChange={(v) => set({ fieldtype: v as FieldType, options: undefined })} options={Object.entries(TYPE).map(([value, label]) => ({ value, label }))} />
        {f.fieldtype === "select" ? <Field label="Lựa chọn, cách nhau dấu phẩy" value={Array.isArray(f.options) ? f.options.join(",") : ""} onChange={(e) => set({ options: e.target.value.split(",") })} />
          : linked ? <Pick label="Trỏ tới loại" value={String(f.options ?? "")} onChange={(v) => set({ options: v })} options={targets.filter((d) => d.is_child === (f.fieldtype === "table")).map((d) => ({ value: d.name, label: d.label }))} /> : null}
        {f.fieldtype !== "table" ? <Field label="Giá trị mặc định" value={f.default == null ? "" : String(f.default)} onChange={(e) => set({ default: e.target.value || undefined })} /> : null}
      </div>
      <div className="flex flex-wrap gap-x-6">
        <Tick checked={!!f.required} onChange={(v) => set({ required: v })}>Bắt buộc nhập</Tick>
        <Tick checked={!!f.unique} disabled={f.fieldtype === "table"} onChange={(v) => set({ unique: v })}>Không được trùng</Tick>
        <Tick checked={!!f.in_list_view} onChange={(v) => set({ in_list_view: v })}>Hiện ở danh sách</Tick>
      </div>
    </li>
  );
}

function Builder({ start, existing }: { start: DocType; existing?: string }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const all = useQuery({ queryKey: ["loai"], queryFn: api.types });
  const [def, setDef] = useState(start);
  const [ask, setAsk] = useState(false);
  const patch = (p: Partial<DocType>) => setDef((d) => ({ ...d, ...p }));
  const setField = (i: number, p: Partial<DocField>) => patch({ fields: def.fields.map((f, k) => (k === i ? { ...f, ...p } : f)) });
  const move = (i: number, by: number) => { const f = [...def.fields]; [f[i], f[i + by]] = [f[i + by], f[i]]; patch({ fields: f }); };
  const named = def.fields.filter((f) => f.fieldname);
  const save = useMutation({
    mutationFn: () => api.saveType({ ...def, fields: named.map((f) => ({ ...f, label: f.label || f.fieldname, ...(Array.isArray(f.options) ? { options: f.options.map((o) => o.trim()).filter(Boolean) } : {}) })) }, existing),
    onSuccess: (d) => { say.ok(`Đã lưu loại «${d.label}».`); void qc.invalidateQueries({ queryKey: ["loai"] }); if (!existing) nav(`/loai-du-lieu/${d.name}`, { replace: true }); },
    onError: say.fail,
  });
  const drop = useMutation({ mutationFn: () => api.dropType(existing!), onSuccess: () => { say.ok("Đã xoá loại dữ liệu."); void qc.invalidateQueries({ queryKey: ["loai"] }); nav("/loai-du-lieu"); }, onError: say.fail });
  return (<>
    <Card>
      <CardHead title="Thông tin chung" />
      <div className="grid gap-4 p-5 sm:grid-cols-2">
        <Field label="Mã loại (chữ thường, số, gạch dưới)" placeholder="thu_vien_hook" value={def.name} disabled={!!existing} onChange={(e) => patch({ name: e.target.value.trim() })} />
        <Field label="Tên hiển thị" placeholder="Thư viện câu mở đầu" value={def.label} onChange={(e) => patch({ label: e.target.value })} />
        <Field label="Nhóm" value={def.module ?? ""} onChange={(e) => patch({ module: e.target.value })} />
        <Field label="Mô tả" value={def.description ?? ""} onChange={(e) => patch({ description: e.target.value })} />
        <Pick label="Mã bản ghi lấy từ đâu" value={def.naming} onChange={(v) => patch({ naming: v })} options={[{ value: "autoincrement", label: "Số tự tăng 1, 2, 3…" }, ...named.filter((f) => ["data", "int", "select", "date"].includes(f.fieldtype)).map((f) => ({ value: `field:${f.fieldname}`, label: `Theo trường «${f.label || f.fieldname}»` }))]} />
        <Pick label="Trường làm tiêu đề" value={def.title_field ?? "-"} onChange={(v) => patch({ title_field: v === "-" ? null : v })} options={[{ value: "-", label: "Dùng mã bản ghi" }, ...named.map((f) => ({ value: f.fieldname, label: f.label || f.fieldname }))]} />
        <Tick className="sm:col-span-2" checked={def.is_child} onChange={(v) => patch({ is_child: v })}>Chỉ dùng làm dòng của «Bảng con» trong loại khác</Tick>
      </div>
    </Card>
    <Card>
      <CardHead title={`Các trường (${named.length})`} hint="Bỏ một trường chỉ ẩn nó đi, dữ liệu đã nhập vẫn còn. «Liên kết» và «Bảng con» cần tạo loại đích trước." action={<Button size="sm" tone="soft" onClick={() => patch({ fields: [...def.fields, { fieldname: "", label: "", fieldtype: "data" }] })}><Plus size={15} aria-hidden /> Thêm trường</Button>} />
      <ul>{def.fields.map((f, i) => <FieldRow key={i} f={f} i={i} total={def.fields.length} targets={all.data?.doctypes ?? []} set={(p) => setField(i, p)} move={(by) => move(i, by)} drop={() => patch({ fields: def.fields.filter((_, k) => k !== i) })} />)}</ul>
    </Card>
    <div className="flex flex-wrap gap-2">
      <Button busy={save.isPending} disabled={!def.name || !named.length} onClick={() => save.mutate()}>Lưu loại dữ liệu</Button>
      {existing && !def.is_child ? <Link to={`/loai-du-lieu/${existing}/ban-ghi`} className={`${LINK} text-navy-2 hover:bg-soft`}>Xem bản ghi</Link> : null}
      {existing ? <Button tone="danger" busy={drop.isPending} onClick={() => setAsk(true)}>Xoá loại này</Button> : null}
    </div>
    <Confirm open={ask} onClose={() => setAsk(false)} title={`Xoá loại «${def.label}»?`} action="Xoá loại" onConfirm={() => { setAsk(false); drop.mutate(); }}><p>Chỉ xoá được khi loại này không còn bản ghi nào.</p></Confirm>
  </>);
}

export function DocTypeBuilder() {
  const { name } = useParams();
  const q = useQuery({ queryKey: ["loai", name], queryFn: () => api.type(name!), enabled: !!name });
  return (
    <Page title={name ? q.data?.label ?? name : "Tạo loại dữ liệu"} about="Khai báo loại này có những trường gì." action={<Back to="/loai-du-lieu">Mọi loại</Back>}>
      {!name ? <Builder start={BLANK} /> : q.isPending ? <Card><Loading rows={6} /></Card> : q.isError ? <Card><Failed error={q.error} retry={() => q.refetch()} /></Card> : <Builder key={name} start={q.data} existing={name} />}
    </Page>
  );
}
