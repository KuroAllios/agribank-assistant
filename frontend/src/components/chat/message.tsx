"use client";

import clsx from "clsx";
import { AlertTriangle, Check, Copy, FileDown, FileText } from "lucide-react";
import { memo, useState } from "react";
import { BrandMark } from "@/components/brand";
import { MarkdownView } from "@/components/markdown-view";
import { API } from "@/lib/api";
import type { ChatMessage, FormRef, Source } from "@/lib/chat";

export const formUrl = (id: string) => `${API}/forms/${id}/download`;

/** Form tags ([F1]) in an answer: a download link once the forms are known, else removed. */
function withFormLinks(text: string, forms: FormRef[] | undefined): string {
  return text.replace(/ ?\[F(\d+)\]/g, (_, n: string) => {
    const f = forms?.find((x) => x.tag === `F${n}`);
    return f ? ` [(tải mẫu)](${formUrl(f.id)})` : "";
  });
}

function FormCards({ forms }: { forms: FormRef[] }) {
  return (
    <div className="mt-4">
      <div className="mb-2 flex items-center gap-2 text-[11.5px] font-semibold tracking-wider text-ink-3 uppercase">
        Biểu mẫu
        <span className="h-px flex-1 bg-line" />
      </div>
      <div className="flex flex-wrap gap-2">
        {forms.map((f) => (
          <a
            key={f.id}
            href={formUrl(f.id)}
            download
            className="group flex max-w-[340px] items-center gap-2.5 rounded-xl border border-brand-200 bg-brand-50/60 px-3 py-2 transition hover:border-brand-300 hover:bg-brand-50 hover:shadow-soft"
          >
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-brand-600 text-white">
              <FileDown className="h-4 w-4" />
            </span>
            <span className="min-w-0">
              <span className="block truncate text-[13px] font-medium text-ink">
                {f.code ? `Mẫu ${f.code}: ` : ""}
                {f.title}
              </span>
              <span className="block truncate text-[11.5px] text-ink-3">
                {f.filename}
              </span>
            </span>
          </a>
        ))}
      </div>
    </div>
  );
}

export function pageLabel(
  s: Pick<Source, "page_start" | "page_end">,
): string | null {
  if (!s.page_start) return null;
  return s.page_end && s.page_end !== s.page_start
    ? `tr. ${s.page_start}–${s.page_end}`
    : `tr. ${s.page_start}`;
}

/** Last part of a heading path ("I. Intro > 3. Login" -> "3. Login"). */
export function lastHeading(title: string): string {
  const parts = title.split(" > ");
  return parts[parts.length - 1] || "";
}

export function UserMessage({ message }: { message: ChatMessage }) {
  return (
    <div
      className={clsx("flex justify-end", message.fresh && "animate-fade-up")}
    >
      <div className="max-w-[85%] rounded-2xl rounded-br-md bg-gradient-to-br from-brand-600 to-brand-700 px-4 py-2.5 text-[14.5px] leading-relaxed whitespace-pre-wrap text-white shadow-[0_6px_18px_-8px_rgb(143_37_65/0.55)]">
        {message.content}
      </div>
    </div>
  );
}

function Thinking({ sources }: { sources: Source[] | null }) {
  return (
    <div
      className="flex items-center gap-2.5 py-1 text-[13.5px] text-ink-3"
      role="status"
    >
      <span className="flex gap-1">
        {[0, 1, 2].map((i) => (
          <span
            key={i}
            className="h-1.5 w-1.5 animate-bounce rounded-full bg-brand-400"
            style={{ animationDelay: `${i * 120}ms` }}
          />
        ))}
      </span>
      {sources === null
        ? "Đang tìm trong tài liệu…"
        : sources.length
          ? `Đã đọc ${sources.length} đoạn từ ${new Set(sources.map((s) => s.document_id)).size} tài liệu, đang trả lời…`
          : "Đang trả lời…"}
    </div>
  );
}

function SourceStrip({
  sources,
  cited,
  active,
  onOpen,
}: {
  sources: Source[];
  cited: Set<number>;
  active: number | null;
  onOpen: (n: number) => void;
}) {
  const [showAll, setShowAll] = useState(false);
  const primary = sources.filter((s) => cited.has(s.n));
  if (primary.length === 0 && !showAll) {
    return (
      <button
        type="button"
        onClick={() => setShowAll(true)}
        className="mt-3 flex cursor-pointer items-center gap-1.5 text-[12px] text-ink-3 transition hover:text-brand-700"
      >
        <FileText className="h-3.5 w-3.5" />
        Đã tìm {sources.length} đoạn, không đoạn nào được trích dẫn. Xem
      </button>
    );
  }
  const rest = sources.filter((s) => !cited.has(s.n));
  const shown = showAll || primary.length === 0 ? sources : primary;

  return (
    <div className="mt-4">
      <div className="mb-2 flex items-center gap-2 text-[11.5px] font-semibold tracking-wider text-ink-3 uppercase">
        Nguồn
        <span className="h-px flex-1 bg-line" />
      </div>
      <div className="flex flex-wrap gap-2">
        {shown.map((s) => (
          <button
            key={s.n}
            type="button"
            onClick={() => onOpen(s.n)}
            className={clsx(
              "group flex max-w-[300px] cursor-pointer items-start gap-2 rounded-xl border px-2.5 py-2 text-left transition",
              active === s.n
                ? "border-brand-300 bg-brand-50 shadow-soft"
                : "border-line bg-surface hover:border-brand-200 hover:shadow-soft",
            )}
          >
            <span
              className={clsx(
                "mt-px flex h-5 min-w-5 items-center justify-center rounded-md px-1 text-[11px] font-semibold",
                active === s.n
                  ? "bg-brand-600 text-white"
                  : "bg-gold-100 text-gold-700",
              )}
            >
              {s.n}
            </span>
            <span className="min-w-0">
              <span className="block truncate text-[12.5px] font-medium text-ink">
                {lastHeading(s.title) || s.document_title}
              </span>
              <span className="flex items-center gap-1 truncate text-[11.5px] text-ink-3">
                <FileText className="h-3 w-3 shrink-0" />
                <span className="truncate">{s.document_title}</span>
                {pageLabel(s) && (
                  <span className="shrink-0">· {pageLabel(s)}</span>
                )}
              </span>
            </span>
          </button>
        ))}
        {!showAll && primary.length > 0 && rest.length > 0 && (
          <button
            type="button"
            onClick={() => setShowAll(true)}
            className="cursor-pointer rounded-xl border border-dashed border-line-strong px-3 py-2 text-[12.5px] text-ink-3 transition hover:border-brand-300 hover:text-brand-700"
          >
            +{rest.length} đoạn khác
          </button>
        )}
      </div>
    </div>
  );
}

/** Memoised: while one answer streams, the earlier ones don't re-render on every chunk. */
export const AssistantMessage = memo(function AssistantMessage({
  message,
  activeCite,
  onCite,
}: {
  message: ChatMessage;
  activeCite: number | null;
  onCite: (messageId: string, n: number) => void;
}) {
  const [copied, setCopied] = useState(false);
  const cited = new Set(
    [...message.content.matchAll(/\[S(\d{1,2})\]/g)].map((m) => Number(m[1])),
  );
  const waiting = message.streaming && !message.content;

  return (
    <div className={clsx("flex gap-3.5", message.fresh && "animate-fade-up")}>
      <BrandMark size={32} className="mt-0.5 h-8 w-8 shrink-0 drop-shadow-sm" />
      <div className="min-w-0 flex-1 pt-1">
        {waiting ? (
          <Thinking
            sources={
              message.sources.length || message.content ? message.sources : null
            }
          />
        ) : (
          <MarkdownView
            source={withFormLinks(
              message.content,
              message.streaming ? undefined : message.forms,
            )}
            onCite={(n) => onCite(message.id, n)}
            activeCite={activeCite}
            zoomable
          />
        )}
        {message.streaming && message.content && (
          <span className="ml-0.5 inline-block h-4 w-[7px] animate-caret rounded-sm bg-brand-500 align-text-bottom" />
        )}
        {message.error && (
          <div className="mt-3 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-red-800">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{message.error}</span>
          </div>
        )}
        {!message.streaming && !!message.forms?.length && (
          <FormCards forms={message.forms} />
        )}
        {!message.streaming && message.sources.length > 0 && (
          <SourceStrip
            sources={message.sources}
            cited={cited}
            active={activeCite}
            onOpen={(n) => onCite(message.id, n)}
          />
        )}
        {!message.streaming && message.content && (
          <div className="mt-2 flex gap-1">
            <button
              type="button"
              onClick={async () => {
                await navigator.clipboard.writeText(
                  message.content.replace(/ ?\[F\d+\]/g, ""),
                );
                setCopied(true);
                setTimeout(() => setCopied(false), 1500);
              }}
              className="flex cursor-pointer items-center gap-1 rounded-md px-1.5 py-1 text-[12px] text-ink-3 transition hover:bg-surface hover:text-ink-2"
            >
              {copied ? (
                <Check className="h-3.5 w-3.5 text-emerald-600" />
              ) : (
                <Copy className="h-3.5 w-3.5" />
              )}
              {copied ? "Đã sao chép" : "Sao chép"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
});
