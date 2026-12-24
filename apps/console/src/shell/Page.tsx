import type { ReactNode } from "react";

/** Đầu mỗi màn: tên màn, một câu nói màn để làm gì, và nút chính (nếu có). */
export function Page({ title, about, action, children }: { title: string; about?: ReactNode; action?: ReactNode; children: ReactNode }) {
  return (
    <>
      <header className="mb-4 flex sm:mb-6 flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[25px] leading-tight sm:text-[32px]">{title}</h1>
          {about ? <p className="mt-1.5 max-w-2xl text-[14.5px] text-muted sm:text-[15.5px]">{about}</p> : null}
        </div>
        {action}
      </header>
      <div className="space-y-5">{children}</div>
    </>
  );
}
