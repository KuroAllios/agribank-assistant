"use client";

import clsx from "clsx";
import { Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { DocStatus } from "@/lib/api";

type Variant = "primary" | "secondary" | "ghost" | "danger";

export function Button({
  variant = "secondary",
  busy,
  className,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  busy?: boolean;
}) {
  return (
    <button
      {...props}
      disabled={props.disabled || busy}
      className={clsx(
        "inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-[13px] font-medium transition disabled:cursor-not-allowed disabled:opacity-50",
        variant === "primary" &&
          "bg-brand-600 text-white shadow-[0_4px_12px_-4px_rgb(143_37_65/0.5)] hover:bg-brand-700",
        variant === "secondary" &&
          "border border-line bg-surface text-ink-2 shadow-soft hover:border-line-strong hover:bg-canvas",
        variant === "ghost" && "text-ink-2 hover:bg-canvas",
        variant === "danger" &&
          "border border-red-200 bg-surface text-red-700 hover:bg-red-50",
        className,
      )}
    >
      {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
      {children}
    </button>
  );
}

const STATUS: Record<DocStatus, { label: string; cls: string }> = {
  pending: { label: "Chờ xử lý", cls: "bg-canvas text-ink-2" },
  parsing: { label: "Đang phân tích", cls: "bg-blue-50 text-blue-700" },
  review: { label: "Cần rà soát", cls: "bg-amber-50 text-amber-800" },
  indexing: { label: "Đang lập chỉ mục", cls: "bg-blue-50 text-blue-700" },
  ready: { label: "Sẵn sàng", cls: "bg-emerald-50 text-emerald-700" },
  failed: { label: "Lỗi", cls: "bg-red-50 text-red-700" },
};

export function StatusBadge({ status }: { status: DocStatus }) {
  const s = STATUS[status] ?? STATUS.pending;
  const busy =
    status === "parsing" || status === "indexing" || status === "pending";
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-current/15 ring-inset",
        s.cls,
      )}
    >
      {busy && <Loader2 className="h-3 w-3 animate-spin" />}
      {s.label}
    </span>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex items-start justify-between gap-4 border-b border-line bg-surface/80 px-6 py-4 backdrop-blur">
      <div className="min-w-0">
        <h1 className="truncate font-display text-[19px] font-semibold tracking-tight text-ink">
          {title}
        </h1>
        {subtitle && (
          <div className="mt-0.5 text-sm text-ink-3">{subtitle}</div>
        )}
      </div>
      {actions && (
        <div className="flex shrink-0 items-center gap-2">{actions}</div>
      )}
    </header>
  );
}

export function ErrorNote({ error }: { error: string | null | undefined }) {
  if (!error) return null;
  return (
    <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
      {error}
    </div>
  );
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
