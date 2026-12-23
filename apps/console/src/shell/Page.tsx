import type { ReactNode } from "react";

/** Đầu mỗi màn: tên màn, một câu nói màn để làm gì, và nút chính (nếu có). */
export function Page({ title, about, action, children }: { title: string; about?: ReactNode; action?: ReactNode; children: ReactNode }) {
  return (
    <>
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[28px] leading-tight sm:text-[32px]">{title}</h1>
          {about ? <p className="mt-1.5 max-w-2xl text-[15.5px] text-muted">{about}</p> : null}
        </div>
        {action}
      </header>
      <div className="space-y-5">{children}</div>
    </>
  );
}
