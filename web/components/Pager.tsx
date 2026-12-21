"use client";
// Thanh số trang dùng chung (Tết, Flash Sale, ngành hàng): Ark UI lo tính dãy số, dấu «…», nhãn trợ năng. Mỗi số là link thật.
import { Pagination } from "@ark-ui/react/pagination";
import Link from "next/link";
import { Icon } from "./Icon";

type Props = { page: number; total: number; per: number; path: string; query?: Record<string, string>; hash?: string };

export function Pager({ page, total, per, path, query = {}, hash = "" }: Props) {
  const pages = Math.ceil(total / per);
  if (pages <= 1) return null;
  const href = (p: number) => {
    const q = new URLSearchParams(query);
    if (p > 1) q.set("trang", String(p));
    return `${path}${q.size ? `?${q}` : ""}${hash}`;
  };
  return (
    <Pagination.Root className="pager" type="link" count={total} pageSize={per} page={page} siblingCount={1} getPageUrl={(d) => href(d.page)}
      translations={{ rootLabel: "Trang", itemLabel: (d) => `Trang ${d.page}`, prevTriggerLabel: "Trang trước", nextTriggerLabel: "Trang sau" }}>
      {page > 1 ? <Pagination.PrevTrigger asChild><Link href={href(page - 1)} rel="prev"><Icon name="back" size={18} /></Link></Pagination.PrevTrigger> : null}
      <Pagination.Context>{(api) => api.pages.map((p, i) => p.type === "page"
        ? <Pagination.Item key={i} {...p} asChild><Link href={href(p.value)} prefetch={false}>{p.value}</Link></Pagination.Item>
        : <Pagination.Ellipsis key={i} index={i}>…</Pagination.Ellipsis>)}</Pagination.Context>
      {page < pages ? <Pagination.NextTrigger asChild><Link href={href(page + 1)} rel="next"><Icon name="back" size={18} /></Link></Pagination.NextTrigger> : null}
    </Pagination.Root>
  );
}
