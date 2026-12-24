import { get, send } from "@/lib/api";

export type FieldType = "data" | "text" | "int" | "float" | "check" | "select" | "date" | "datetime" | "link" | "table" | "json";
export type DocField = {
  fieldname: string; label: string; fieldtype: FieldType;
  /** «Chọn 1»: danh sách lựa chọn; «Liên kết» và «Bảng con»: mã loại dữ liệu đích. */
  options?: string[] | string;
  required?: boolean; unique?: boolean; in_list_view?: boolean; read_only?: boolean; default?: unknown; description?: string;
};
export type DocType = { name: string; label: string; module: string | null; description: string | null; fields: DocField[]; is_child: boolean; title_field: string | null; naming: string; records?: number };
export type Data = Record<string, unknown>;
export type DocRecord = { name: string; data: Data; title?: string; modified_at: number };

export const TYPE: Record<FieldType, string> = { data: "Chữ ngắn", text: "Văn bản dài", int: "Số nguyên", float: "Số thập phân", check: "Có hoặc không", select: "Chọn 1", date: "Ngày", datetime: "Ngày giờ", link: "Liên kết", table: "Bảng con", json: "JSON" };

const q = encodeURIComponent;
export const api = {
  types: () => get<{ doctypes: DocType[] }>("/api/doctypes"),
  type: (name: string) => get<DocType>(`/api/doctypes/${q(name)}`),
  saveType: (def: DocType, existing?: string) => send<DocType>(existing ? `/api/doctypes/${q(existing)}` : "/api/doctypes", existing ? "PUT" : "POST", def),
  dropType: (name: string) => send(`/api/doctypes/${q(name)}`, "DELETE"),
  records: (type: string, text: string, page: number) => get<{ doctype: DocType; records: DocRecord[]; total: number }>(`/api/doc/${q(type)}?limit=50&offset=${(page - 1) * 50}&q=${q(text)}`),
  record: (type: string, name: string) => get<DocRecord>(`/api/doc/${q(type)}/${q(name)}`),
  saveRecord: (type: string, data: Data, name?: string) => send<DocRecord>(name ? `/api/doc/${q(type)}/${q(name)}` : `/api/doc/${q(type)}`, name ? "PUT" : "POST", data),
  dropRecord: (type: string, name: string) => send(`/api/doc/${q(type)}/${q(name)}`, "DELETE"),
  options: (type: string) => get<{ options: { name: string; title: string }[] }>(`/api/doc/${q(type)}/options`),
};

export function shown(field: DocField, value: unknown): string {
  if (value == null || value === "") return "trống";
  if (field.fieldtype === "check") return value ? "Có" : "Không";
  if (field.fieldtype === "table") return `${(value as unknown[]).length} dòng`;
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}
