"use client";

import clsx from "clsx";
import {
  ArrowUp,
  Check,
  ChevronDown,
  Cpu,
  Library,
  Square,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { type Collection, KIND_LABELS } from "@/lib/api";

/** Close a popover on outside click or Escape. */
function useDismiss(
  open: boolean,
  close: () => void,
  ref: React.RefObject<HTMLDivElement | null>,
) {
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) =>
      !ref.current?.contains(e.target as Node) && close();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, close, ref]);
}

export function KnowledgePicker({
  collections,
  selected,
  onChange,
}: {
  collections: Collection[];
  selected: string[];
  onChange: (ids: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, close, ref);

  const label =
    selected.length === 0
      ? "Không dùng tài liệu"
      : selected.length === collections.length
        ? "Tất cả tài liệu"
        : selected.length === 1
          ? (collections.find((c) => c.id === selected[0])?.name ??
            "1 bộ tài liệu")
          : `${selected.length} bộ tài liệu`;

  const toggle = (id: string) =>
    onChange(
      selected.includes(id)
        ? selected.filter((x) => x !== id)
        : [...selected, id],
    );

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="listbox"
        className={clsx(
          "flex max-w-[260px] cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[12.5px] font-medium transition",
          selected.length
            ? "bg-brand-50 text-brand-700 hover:bg-brand-100"
            : "text-ink-3 hover:bg-canvas hover:text-ink-2",
        )}
      >
        <Library className="h-3.5 w-3.5 shrink-0" />
        <span className="truncate">{label}</span>
        <ChevronDown
          className={clsx(
            "h-3.5 w-3.5 shrink-0 transition",
            open && "rotate-180",
          )}
        />
      </button>
      {open && (
        <div
          role="listbox"
          aria-multiselectable="true"
          className="absolute bottom-full left-0 z-30 mb-2 w-80 animate-fade-up overflow-hidden rounded-xl border border-line bg-surface shadow-lift"
        >
          <div className="flex items-center justify-between border-b border-line px-3.5 py-2.5">
            <span className="text-[12px] font-semibold tracking-wide text-ink-3 uppercase">
              Tìm trong
            </span>
            <div className="flex gap-2 text-[12px]">
              <button
                type="button"
                className="cursor-pointer text-brand-600 hover:underline"
                onClick={() => onChange(collections.map((c) => c.id))}
              >
                Tất cả
              </button>
              <button
                type="button"
                className="cursor-pointer text-ink-3 hover:underline"
                onClick={() => onChange([])}
              >
                Bỏ chọn
              </button>
            </div>
          </div>
          <ul className="max-h-72 overflow-y-auto p-1.5">
            {collections.length === 0 && (
              <li className="px-3 py-4 text-center text-[13px] text-ink-3">
                Chưa có bộ tài liệu nào.
              </li>
            )}
            {collections.map((c) => {
              const on = selected.includes(c.id);
              return (
                <li key={c.id}>
                  <button
                    type="button"
                    role="option"
                    aria-selected={on}
                    onClick={() => toggle(c.id)}
                    className="flex w-full cursor-pointer items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition hover:bg-canvas"
                  >
                    <span
                      className={clsx(
                        "mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded border transition",
                        on
                          ? "border-brand-600 bg-brand-600 text-white"
                          : "border-line-strong bg-white",
                      )}
                    >
                      {on && <Check className="h-3 w-3" strokeWidth={3} />}
                    </span>
                    <span className="min-w-0">
                      <span className="block truncate text-[13.5px] font-medium text-ink">
                        {c.name}
                      </span>
                      <span className="block text-[12px] text-ink-3">
                        {c.document_count} tài liệu ·{" "}
                        {KIND_LABELS[c.kind] ?? c.kind}
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}

export function ModelPicker({
  models,
  descriptions,
  value,
  onChange,
}: {
  models: string[];
  descriptions: Record<string, string>;
  value: string;
  onChange: (m: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, close, ref);

  // Focus the chosen model when the list opens; arrows move between options.
  useEffect(() => {
    if (open)
      list.current
        ?.querySelector<HTMLButtonElement>("[aria-selected=true]")
        ?.focus();
  }, [open]);
  const onListKey = (e: React.KeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const items = [
      ...(list.current?.querySelectorAll<HTMLButtonElement>("button") ?? []),
    ];
    const i = items.indexOf(document.activeElement as HTMLButtonElement);
    const next = e.key === "ArrowDown" ? i + 1 : i - 1;
    items[(next + items.length) % items.length]?.focus();
  };

  const pick = (m: string) => {
    onChange(m);
    setOpen(false);
  };

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-label={`Mô hình: ${value}`}
        className="flex max-w-[240px] cursor-pointer items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-[12.5px] font-medium text-ink-3 transition hover:bg-canvas hover:text-ink-2"
      >
        <Cpu className="h-3.5 w-3.5 shrink-0" />
        <span className="truncate">{value}</span>
        <ChevronDown
          className={clsx(
            "h-3.5 w-3.5 shrink-0 transition",
            open && "rotate-180",
          )}
        />
      </button>
      {open && (
        <div className="absolute bottom-full left-0 z-30 mb-2 w-80 animate-fade-up overflow-hidden rounded-xl border border-line bg-surface shadow-lift">
          <div className="border-b border-line px-3.5 py-2.5 text-[12px] font-semibold tracking-wide text-ink-3 uppercase">
            Mô hình
          </div>
          <ul
            ref={list}
            role="listbox"
            aria-label="Mô hình"
            onKeyDown={onListKey}
            className="max-h-80 overflow-y-auto p-1.5"
          >
            {models.map((m) => {
              const on = m === value;
              return (
                <li key={m}>
                  <button
                    type="button"
                    role="option"
                    aria-selected={on}
                    onClick={() => pick(m)}
                    className={clsx(
                      "flex w-full cursor-pointer items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition focus:outline-none",
                      on ? "bg-brand-50" : "hover:bg-canvas focus:bg-canvas",
                    )}
                  >
                    <span className="min-w-0 flex-1">
                      <span
                        className={clsx(
                          "block truncate font-mono text-[12.5px]",
                          on ? "font-semibold text-brand-700" : "text-ink",
                        )}
                      >
                        {m}
                      </span>
                      {descriptions[m] && (
                        <span className="block text-[12px] leading-snug text-ink-3">
                          {descriptions[m]}
                        </span>
                      )}
                    </span>
                    {on && (
                      <Check
                        className="mt-0.5 h-4 w-4 shrink-0 text-brand-600"
                        strokeWidth={2.5}
                      />
                    )}
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}

export function Composer({
  onSend,
  onStop,
  streaming,
  collections,
  selected,
  onSelectedChange,
  models,
  descriptions,
  model,
  onModelChange,
  autoFocus,
  draft,
  onDraftChange,
}: {
  onSend: (text: string) => void;
  onStop: () => void;
  streaming: boolean;
  collections: Collection[];
  selected: string[];
  onSelectedChange: (ids: string[]) => void;
  models: string[];
  descriptions: Record<string, string>;
  model: string;
  onModelChange: (m: string) => void;
  autoFocus?: boolean;
  draft: string;
  onDraftChange: (s: string) => void;
}) {
  const ref = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "0px";
    el.style.height = `${Math.min(el.scrollHeight, 240)}px`;
  }, [draft]);

  useEffect(() => {
    if (autoFocus) ref.current?.focus();
  }, [autoFocus]);

  const send = () => {
    const text = draft.trim();
    if (!text || streaming) return;
    onSend(text);
  };

  return (
    <div className="rounded-2xl border border-line bg-surface shadow-soft transition focus-within:border-brand-300 focus-within:shadow-lift focus-within:ring-4 focus-within:ring-brand-100/70">
      <label htmlFor="chat-input" className="sr-only">
        Nội dung câu hỏi
      </label>
      <textarea
        id="chat-input"
        ref={ref}
        value={draft}
        rows={1}
        onChange={(e) => onDraftChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            send();
          }
        }}
        placeholder="Hỏi về quy trình, hệ thống hoặc mã nguồn…"
        className="block max-h-60 w-full resize-none bg-transparent px-4 pt-3.5 pb-1 text-[15px] leading-6 text-ink placeholder:text-ink-3/80 focus:outline-none focus-visible:outline-none"
      />
      <div className="flex items-center gap-1 px-2.5 pt-1 pb-2.5">
        <KnowledgePicker
          collections={collections}
          selected={selected}
          onChange={onSelectedChange}
        />
        {models.length > 1 ? (
          <ModelPicker
            models={models}
            descriptions={descriptions}
            value={model}
            onChange={onModelChange}
          />
        ) : (
          model && (
            <span
              className="flex items-center gap-1.5 px-2.5 py-1.5 text-[12.5px] text-ink-3"
              title="Mô hình"
            >
              <Cpu className="h-3.5 w-3.5" />
              {model.split("/").pop()}
            </span>
          )
        )}
        <span className="ml-auto hidden pr-2 text-[11.5px] text-ink-3 sm:block">
          <kbd className="font-sans">Enter</kbd> để gửi ·{" "}
          <kbd className="font-sans">Shift+Enter</kbd> xuống dòng
        </span>
        {streaming ? (
          <button
            type="button"
            onClick={onStop}
            aria-label="Dừng"
            className="flex h-9 w-9 cursor-pointer items-center justify-center rounded-xl bg-ink text-white transition hover:bg-ink-2"
          >
            <Square className="h-3.5 w-3.5 fill-current" />
          </button>
        ) : (
          <button
            type="button"
            onClick={send}
            disabled={!draft.trim()}
            aria-label="Gửi"
            className="flex h-9 w-9 cursor-pointer items-center justify-center rounded-xl bg-brand-600 text-white shadow-[0_4px_12px_-4px_rgb(143_37_65/0.6)] transition hover:bg-brand-700 disabled:cursor-not-allowed disabled:bg-line-strong disabled:shadow-none"
          >
            <ArrowUp className="h-4.5 w-4.5" strokeWidth={2.4} />
          </button>
        )}
      </div>
    </div>
  );
}
