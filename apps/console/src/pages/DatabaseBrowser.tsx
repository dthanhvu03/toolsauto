import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { get, send } from "@/lib/api";
import { cn } from "@/lib/cn";
import { num } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Button } from "@/ui/Button";
import { Card, CardHead } from "@/ui/Card";
import { Confirm } from "@/ui/Confirm";
import { Drawer } from "@/ui/Drawer";
import { Field } from "@/ui/Field";
import { SearchBox } from "@/ui/SearchBox";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { say } from "@/ui/toast";

type Row = Record<string, unknown>;
type Tables = { tables: { name: string; count: number }[]; total: number };
type Preview = { columns: string[]; rows: Row[]; total_rows: number };
type SqlResult = { status: "success" | "error" | "require_confirm"; message?: string; normalized?: string; columns?: string[]; rows?: Row[]; affected_rows?: number };

const LIMIT = 50;
const show = (v: unknown) => (v == null ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));

/** Bảng dữ liệu thô: cuộn ngang trong khung, ô dài cắt bớt; bấm một dòng để xem đủ từng cột. */
function Grid({ columns, rows, label }: { columns: string[]; rows: Row[]; label: string }) {
  const [open, setOpen] = useState<Row | null>(null);
  return (
    <>
      <div className="max-h-[70vh] overflow-auto border-t border-line" tabIndex={0} role="region" aria-label={label}>
        <table className="w-full border-collapse text-left text-[13.5px]">
          <thead className="sticky top-0 bg-paper">
            <tr>{columns.map((c) => <th key={c} scope="col" className="whitespace-nowrap border-b border-line px-3 py-2 font-bold text-navy-2">{c}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} className="cursor-pointer border-b border-line last:border-b-0 hover:bg-soft" onClick={() => setOpen(row)}>
                {columns.map((c, j) => (
                  <td key={c} className={cn("max-w-[16rem] truncate px-3 py-2", row[c] == null && "text-muted")}>
                    {j === 0 ? <button type="button" className="tnum font-bold text-water underline-offset-2 hover:underline" aria-label={`Xem đủ dòng ${show(row[c]) || i + 1}`}>{show(row[c]) || "∅"}</button> : row[c] == null ? "∅" : show(row[c])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Drawer open={!!open} onClose={() => setOpen(null)} title="Một dòng dữ liệu">
        <dl className="space-y-3">
          {columns.map((c) => (
            <div key={c}>
              <dt className="text-[13px] font-bold text-muted">{c}</dt>
              <dd className={cn("mt-0.5 whitespace-pre-wrap text-[14.5px] wrap-anywhere", open?.[c] == null && "text-muted")}>{open?.[c] == null ? "∅ (trống)" : show(open[c])}</dd>
            </div>
          ))}
        </dl>
      </Drawer>
    </>
  );
}

function TableView() {
  const f = useFilters();
  const [name, setName] = useState("");
  const table = f.get("bang");
  const find = f.get("tim");
  const data = useRef<HTMLDivElement>(null);
  const list = useQuery({ queryKey: ["co-so-du-lieu"], queryFn: () => get<Tables>("/api/admin/database") });
  const preview = useQuery({
    queryKey: ["co-so-du-lieu", table, find],
    queryFn: () => get<Preview>(`/api/admin/database/tables/${encodeURIComponent(table)}?${new URLSearchParams({ limit: String(LIMIT), ...(find ? { q: find } : {}) })}`),
    enabled: !!table,
  });
  if (list.isPending) return <Card><Loading rows={8} /></Card>;
  if (list.isError) return <Card><Failed error={list.error} retry={list.refetch} /></Card>;
  const tables = list.data.tables.filter((t) => t.name.toLowerCase().includes(name.trim().toLowerCase()));
  return (
    <div className="grid items-start gap-5 xl:grid-cols-[20rem_minmax(0,1fr)]">
      <Card>
        <CardHead title={`Bảng (${num(list.data.total)})`} hint="Bấm tên bảng để xem dữ liệu." />
        <div className="px-5 py-3"><Field label="Lọc tên bảng" hideLabel search placeholder="Lọc tên bảng" value={name} onChange={(e) => setName(e.target.value)} /></div>
        {tables.length === 0 ? <Empty title="Không có bảng nào khớp" /> : (
          <ul className="max-h-[32vh] overflow-y-auto border-t border-line xl:max-h-[70vh]">
            {tables.map((t) => (
              <li key={t.name} className="border-t border-line first:border-t-0">
                <button type="button" aria-pressed={t.name === table} onClick={() => { f.set({ bang: t.name, tim: "" }); if (window.innerWidth < 1280) requestAnimationFrame(() => data.current?.scrollIntoView({ block: "start" })); }}
                  className={cn("flex min-h-11 w-full items-center justify-between gap-3 px-5 py-2 text-left hover:bg-soft", t.name === table && "bg-leaf-soft font-bold text-leaf-deep")}>
                  <span className="min-w-0 text-[14px] wrap-anywhere">{t.name}</span><span className="tnum shrink-0 text-[13px] text-muted">{num(t.count)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <div ref={data} className="min-w-0 scroll-mt-[72px]"><Card>
        {!table ? <Empty title="Chưa chọn bảng">Chọn một bảng ở danh sách để xem dữ liệu.</Empty> : (
          <>
            <CardHead title={table}
              hint={preview.data ? `${find ? `${num(preview.data.total_rows)} dòng khớp «${find}»` : `${num(preview.data.total_rows)} dòng`}.${preview.data.total_rows > preview.data.rows.length ? ` Đang hiện ${num(preview.data.rows.length)} dòng mới nhất.` : ""} Chỉ xem, không sửa ở đây.` : "Đang đọc…"}
              action={<SearchBox key={table} label="Tìm trong bảng" placeholder="Tìm trong mọi cột" value={find} onSearch={(v) => f.set({ tim: v })} />} />
            {preview.isPending ? <Loading rows={8} /> : preview.isError ? <Failed error={preview.error} retry={preview.refetch} />
              : preview.data.rows.length === 0 ? <Empty title={find ? "Không có dòng nào khớp" : "Bảng chưa có dòng nào"} />
              : <Grid columns={preview.data.columns} rows={preview.data.rows} label={`Dữ liệu bảng ${table}`} />}
          </>
        )}
      </Card></div>
    </div>
  );
}

function SqlView() {
  const [sql, setSql] = useState("");
  const [ask, setAsk] = useState<SqlResult | null>(null);
  const run = useMutation({
    mutationFn: (confirmed: boolean) => send<SqlResult>("/api/admin/database/sql", "POST", { sql, confirmed }),
    onSuccess: (r) => { if (r.status === "require_confirm") setAsk(r); else if (r.status === "success" && !r.columns) say.ok(`Đã chạy, ${num(r.affected_rows ?? 0)} dòng thay đổi.`); },
    onError: say.fail,
  });
  const r = run.data && run.data.status !== "require_confirm" ? run.data : null;
  return (
    <>
      <Card>
        <CardHead title="Chạy câu lệnh SQL" hint="Câu SELECT chạy thẳng, tối đa 500 dòng. Câu thay đổi dữ liệu thì máy chủ hỏi lại trước khi chạy; câu bị cấm thì máy chủ từ chối." />
        <div className="space-y-3 border-t border-line p-5">
          <label htmlFor="sql" className="sr-only">Câu lệnh SQL</label>
          <textarea id="sql" value={sql} onChange={(e) => setSql(e.target.value)} spellCheck={false} placeholder="SELECT * FROM jobs ORDER BY id DESC LIMIT 20"
            className="min-h-[8rem] w-full rounded-xl border border-line bg-card p-3 font-mono text-[14px] outline-none focus:border-leaf focus:ring-2 focus:ring-leaf/30" />
          <Button onClick={() => run.mutate(false)} busy={run.isPending} disabled={!sql.trim()}><Play size={16} aria-hidden /> Chạy</Button>
        </div>
      </Card>
      {r ? (
        <Card className="min-w-0">
          {r.status === "error" ? <p className="px-5 py-4 text-[14.5px] font-bold text-danger wrap-anywhere" role="alert">{r.message}</p>
            : r.columns ? (<>
              <CardHead title={`Kết quả (${num(r.rows?.length ?? 0)} dòng)`} hint="Bấm một dòng để xem đủ từng cột." />
              {r.rows?.length ? <Grid columns={r.columns} rows={r.rows} label="Kết quả câu lệnh" /> : <Empty title="Câu lệnh không trả dòng nào" />}
            </>) : <p className="px-5 py-4 text-[14.5px] font-bold text-leaf-deep" role="status">Đã chạy, {num(r.affected_rows ?? 0)} dòng thay đổi.</p>}
        </Card>
      ) : null}
      <Confirm open={!!ask} onClose={() => setAsk(null)} title="Câu lệnh này thay đổi dữ liệu" action="Chạy câu lệnh" cancel="Thôi, không chạy" busy={run.isPending}
        onConfirm={() => { setAsk(null); run.mutate(true); }}>
        <p>Chạy rồi thì không hoàn lại được từ trang này. Máy chủ sẽ chạy đúng câu dưới đây:</p>
        <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap rounded-xl bg-soft p-3 font-mono text-[13px] wrap-anywhere">{ask?.normalized ?? sql}</pre>
      </Confirm>
    </>
  );
}

const VIEWS = [{ value: "bang", label: "Xem bảng" }, { value: "sql", label: "Chạy SQL" }];

export function DatabaseBrowser() {
  const f = useFilters();
  const view = f.get("xem") === "sql" ? "sql" : "bang";
  return (
    <Page title="Cơ sở dữ liệu" about="Dữ liệu gốc của tool video trong Postgres: xem từng bảng, hoặc chạy câu lệnh SQL. Dữ liệu của hai bot bán hàng nằm ở file riêng, không có ở đây.">
      <Segments label="Phần đang xem" items={VIEWS} value={view} onChange={(v) => f.set({ xem: v === "sql" ? "sql" : "" })} />
      {view === "sql" ? <SqlView /> : <TableView />}
    </Page>
  );
}
