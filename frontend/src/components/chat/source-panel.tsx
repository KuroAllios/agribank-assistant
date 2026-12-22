"use client";

import {
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  FileText,
  X,
} from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";
import { MarkdownView } from "@/components/markdown-view";
import type { Source } from "@/lib/chat";
import { pageLabel } from "./message";

export function SourcePanel({
  sources,
  n,
  onSelect,
  onClose,
}: {
  sources: Source[];
  n: number;
  onSelect: (n: number) => void;
  onClose: () => void;
}) {
  const i = sources.findIndex((s) => s.n === n);
  const s = sources[i];

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  if (!s) return null;
  const path = s.title.split(" > ").filter(Boolean);

  return (
    <aside
      aria-label="Nguồn"
      className="flex w-[440px] shrink-0 animate-fade-in flex-col border-l border-line bg-surface max-lg:absolute max-lg:inset-y-0 max-lg:right-0 max-lg:z-20 max-lg:shadow-lift"
    >
      <header className="flex items-center gap-2 border-b border-line px-4 py-3">
        <span className="flex h-6 min-w-6 items-center justify-center rounded-md bg-brand-600 px-1.5 text-[12px] font-semibold text-white">
          {s.n}
        </span>
        <span className="text-[13px] font-semibold text-ink">Nguồn</span>
        <span className="text-[12px] text-ink-3">
          {i + 1}/{sources.length}
        </span>
        <div className="ml-auto flex items-center gap-0.5">
          <button
            type="button"
            aria-label="Nguồn trước"
            disabled={i === 0}
            onClick={() => onSelect(sources[i - 1].n)}
            className="cursor-pointer rounded-md p-1.5 text-ink-3 transition hover:bg-canvas hover:text-ink disabled:cursor-default disabled:opacity-30"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            aria-label="Nguồn sau"
            disabled={i === sources.length - 1}
            onClick={() => onSelect(sources[i + 1].n)}
            className="cursor-pointer rounded-md p-1.5 text-ink-3 transition hover:bg-canvas hover:text-ink disabled:cursor-default disabled:opacity-30"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
          <button
            type="button"
            aria-label="Đóng"
            onClick={onClose}
            className="cursor-pointer rounded-md p-1.5 text-ink-3 transition hover:bg-canvas hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </header>

      <div className="border-b border-line bg-canvas/60 px-4 py-3">
        <div className="flex items-start gap-2">
          <FileText className="mt-0.5 h-4 w-4 shrink-0 text-brand-600" />
          <div className="min-w-0">
            <div className="text-[13.5px] leading-snug font-semibold text-ink">
              {s.document_title}
            </div>
            <div className="mt-0.5 truncate text-[12px] text-ink-3">
              {s.filename}
              {pageLabel(s) && ` · ${pageLabel(s)}`}
            </div>
          </div>
        </div>
        {path.length > 0 && (
          <nav
            aria-label="Mục"
            className="mt-2.5 flex flex-wrap items-center gap-1 text-[12px]"
          >
            {path.map((p, k) => (
              <span key={k} className="flex items-center gap-1">
                {k > 0 && <ChevronRight className="h-3 w-3 text-ink-3" />}
                <span
                  className={
                    k === path.length - 1
                      ? "font-medium text-brand-700"
                      : "text-ink-3"
                  }
                >
                  {p}
                </span>
              </span>
            ))}
          </nav>
        )}
        <Link
          href={`/document/?id=${s.document_id}`}
          className="mt-3 inline-flex items-center gap-1 text-[12.5px] font-medium text-brand-600 hover:text-brand-700 hover:underline"
        >
          Mở tài liệu <ArrowUpRight className="h-3.5 w-3.5" />
        </Link>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
        <MarkdownView source={s.content} zoomable className="text-[13.5px]" />
      </div>
    </aside>
  );
}
