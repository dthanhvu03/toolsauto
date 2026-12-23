import type { ReactNode } from "react";
import { CircleAlert, Leaf } from "lucide-react";
import { Button } from "./Button";

/** Khung chờ tải: giữ chỗ đúng chiều cao để trang không nhảy. */
export function Loading({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-2 p-5" role="status" aria-label="Đang tải">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-11 animate-pulse rounded-xl bg-soft" />
      ))}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-12 text-center">
      <span className="grid h-12 w-12 place-items-center rounded-full bg-leaf-soft text-leaf-deep">
        <Leaf size={22} aria-hidden />
      </span>
      <p className="text-[16px] font-extrabold">{title}</p>
      {children ? <div className="max-w-md text-[14px] text-muted">{children}</div> : null}
    </div>
  );
}

export function Failed({ error, retry }: { error: unknown; retry?: () => void }) {
  const text = error instanceof Error ? error.message : "Không tải được dữ liệu.";
  return (
    <div className="m-5 flex flex-wrap items-center gap-3 rounded-xl bg-danger-soft px-4 py-3 text-danger" role="alert">
      <CircleAlert size={20} aria-hidden className="shrink-0" />
      <p className="min-w-0 flex-1 font-semibold wrap-anywhere">{text}</p>
      {retry ? (
        <Button tone="danger" size="sm" onClick={retry}>
          Tải lại
        </Button>
      ) : null}
    </div>
  );
}
