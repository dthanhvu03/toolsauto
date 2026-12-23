import { ExternalLink } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/shared/lib/cn";

export function PageHeader({
  title,
  subtitle,
  classicHref,
  classicLabel = "Giao diện cũ",
  classicHover = "hover:underline",
  actions,
}: {
  title: string;
  subtitle?: ReactNode;
  classicHref?: string;
  classicLabel?: string;
  classicHover?: string;
  /** Nút bên phải tiêu đề — vd ⚙️ `ScreenSettingsButton`. */
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">{title}</h1>
        {subtitle != null && subtitle !== "" ? (
          <p className="mt-1 text-sm text-slate-500">{subtitle}</p>
        ) : null}
      </div>
      <div className="flex items-center gap-3">
      {classicHref ? (
        <a
          href={classicHref}
          className={cn(
            "inline-flex items-center gap-1 text-xs font-medium text-slate-400",
            classicHover
          )}
        >
          {classicLabel} <ExternalLink className="size-3" />
        </a>
      ) : null}
      {actions}
      </div>
    </div>
  );
}
