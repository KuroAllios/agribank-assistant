"use client";

import { markdown } from "@codemirror/lang-markdown";
import { EditorView } from "@codemirror/view";
import CodeMirror from "@uiw/react-codemirror";
import clsx from "clsx";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Eye,
  ListTree,
  Save,
  FilePenLine,
  PanelLeftOpen,
} from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useResource } from "@/lib/use-resource";
import { MarkdownView } from "@/components/markdown-view";
import { Button, ErrorNote, StatusBadge } from "@/components/ui";
import {
  api,
  type ChunkPreview,
  type DocumentDetail,
  json,
  type ParseWarning,
} from "@/lib/api";
import { SourcePane } from "./source-pane";

type RightTab = "preview" | "checks" | "chunks";

const WARNING_LABELS: Record<string, string> = {
  missed_picture: "Ảnh được chèn theo vị trí",
  table_damaged: "Bảng được giữ dạng ảnh",
  heading_inferred: "Cấp tiêu đề được suy đoán",
  toc_entry_unmatched: "Không tìm thấy mục lục tương ứng",
  ocr_failed_page: "OCR lỗi ở trang",
};

const PAGE_MARK = /<!--page:(\d+)-->/g;

function pageAt(text: string, pos: number): number | null {
  let page: number | null = null;
  for (const m of text.slice(0, pos).matchAll(PAGE_MARK)) page = Number(m[1]);
  return page;
}

export function ReviewEditor() {
  const id = useSearchParams().get("id") ?? "";
  const [busyDoc, setBusyDoc] = useState(false);
  const {
    data: doc,
    error,
    reload,
  } = useResource<DocumentDetail>(
    `/documents/${id}`,
    busyDoc ? 2500 : undefined,
  );
  // Follow parsing / indexing in the background.
  const processing =
    !!doc && ["pending", "parsing", "indexing"].includes(doc.status);
  if (processing !== busyDoc) setBusyDoc(processing);

  if (error && !doc)
    return (
      <div className="p-6">
        <ErrorNote error={error} />
      </div>
    );
  if (!doc) return <div className="p-6 text-sm text-ink-3">Đang tải…</div>;
  if (doc.draft == null || ["pending", "parsing"].includes(doc.status)) {
    return (
      <div className="flex h-full flex-col">
        <div className="flex items-center gap-3 border-b border-line bg-surface px-4 py-3">
          <Link
            href={`/collection/?id=${doc.collection_id}`}
            className="text-ink-3 hover:text-ink-2"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <h1 className="font-semibold">{doc.title || doc.filename}</h1>
          <StatusBadge status={doc.status} />
        </div>
        <div className="p-4">
          <ErrorNote error={doc.error} />
        </div>
        <div className="flex flex-1 items-center justify-center text-sm text-ink-3">
          {doc.status === "failed"
            ? "Phân tích lỗi. Phân tích lại từ trang bộ tài liệu."
            : "Đang phân tích tài liệu… Trang sẽ tự cập nhật."}
        </div>
      </div>
    );
  }
  // Keyed: a new parse result starts a fresh editor; saves/approvals keep the local draft.
  return (
    <Workspace
      key={`${doc.id}:${doc.parse_report.seconds ?? ""}`}
      doc={doc}
      reload={reload}
    />
  );
}

function Workspace({
  doc,
  reload,
}: {
  doc: DocumentDetail;
  reload: () => void;
}) {
  const id = doc.id;
  const [draft, setDraft] = useState(doc.draft ?? "");
  const [saved, setSaved] = useState(doc.draft ?? "");
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<RightTab>("preview");
  // Remembered across documents. This component mounts only after the document has loaded in
  // the browser, so localStorage is available here.
  const [showSource, setShowSourceState] = useState(
    () => localStorage.getItem("review.source") !== "hidden",
  );
  const setShowSource = (v: boolean) => {
    setShowSourceState(v);
    localStorage.setItem("review.source", v ? "shown" : "hidden");
  };
  const [currentPage, setCurrentPage] = useState<number | null>(null);
  const [busy, setBusy] = useState<"save" | "approve" | null>(null);
  const view = useRef<EditorView | null>(null);
  const dirty = draft !== saved;

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty) e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const save = useCallback(async () => {
    setBusy("save");
    setError(null);
    try {
      await api(`/documents/${id}/draft`, json("PUT", { draft }));
      setSaved(draft);
      reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }, [draft, id, reload]);

  async function approve() {
    setBusy("approve");
    setError(null);
    try {
      if (dirty) {
        await api(`/documents/${id}/draft`, json("PUT", { draft }));
        setSaved(draft);
      }
      await api(`/documents/${id}/approve`, { method: "POST" });
      reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  // Ctrl/Cmd+S saves.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "s") {
        e.preventDefault();
        if (dirty && doc?.can_manage) save();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [dirty, doc?.can_manage, save]);

  function jumpTo(index: number) {
    const v = view.current;
    if (!v || index < 0) return;
    v.dispatch({
      selection: { anchor: index },
      effects: EditorView.scrollIntoView(index, { y: "start", yMargin: 40 }),
    });
    v.focus();
  }

  function jumpToWarning(w: ParseWarning) {
    if (w.ref) {
      const i = draft.indexOf(`asset:${w.ref}`);
      if (i >= 0) return jumpTo(draft.lastIndexOf("\n", i) + 1);
    }
    if (w.code === "heading_inferred") {
      const text = w.message.split(": ").slice(1).join(": ");
      const i = draft.indexOf(text.slice(0, 40));
      if (i >= 0) return jumpTo(draft.lastIndexOf("\n", i) + 1);
    }
    if (w.page) jumpTo(draft.indexOf(`<!--page:${w.page}-->`));
  }

  function insertAtCursor(text: string) {
    const v = view.current;
    if (!v) return;
    const pos = v.state.selection.main.head;
    v.dispatch({
      changes: { from: pos, insert: text },
      selection: { anchor: pos + text.length },
    });
  }

  const extensions = useMemo(
    () => [
      markdown(),
      EditorView.lineWrapping,
      EditorView.theme({
        "&": { fontSize: "13px" },
        ".cm-scroller": { fontFamily: "var(--font-mono)", lineHeight: "1.6" },
        ".cm-gutters": {
          backgroundColor: "var(--color-canvas)",
          borderRight: "1px solid var(--color-line)",
        },
        ".cm-activeLine": { backgroundColor: "rgb(143 37 65 / 0.04)" },
        ".cm-activeLineGutter": { backgroundColor: "rgb(143 37 65 / 0.08)" },
        "&.cm-focused": { outline: "none" },
      }),
    ],
    [],
  );
  const editable =
    !!doc?.can_manage && !["pending", "parsing"].includes(doc?.status ?? "");

  const warnings = doc.parse_report.warnings ?? [];
  const report = doc.parse_report;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="flex items-center gap-3 border-b border-line bg-surface px-4 py-2.5">
        <Link
          href={`/collection/?id=${doc.collection_id}`}
          className="text-ink-3 hover:text-ink-2"
        >
          <ArrowLeft className="h-4 w-4" />
        </Link>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h1 className="truncate font-semibold">
              {doc.title || doc.filename}
            </h1>
            <StatusBadge status={doc.status} />
            {dirty && <span className="text-xs text-amber-700">Chưa lưu</span>}
          </div>
          <div className="truncate text-xs text-ink-3">
            {doc.filename}
            {report.route &&
              ` · đọc bằng ${report.route === "vlm" ? "OCR (dots.ocr)" : "Docling"}`}
            {report.pages ? ` · ${report.pages} trang` : ""}
            {report.figures != null && ` · ${report.figures} hình`}
            {report.tables && ` · ${report.tables.length} bảng`}
            {doc.reviewed_at &&
              ` · duyệt bởi ${doc.reviewed_by} ${new Date(doc.reviewed_at).toLocaleString("vi-VN")}`}
          </div>
        </div>
        {doc.can_manage && (
          <>
            <Button
              onClick={save}
              busy={busy === "save"}
              disabled={!dirty || !editable}
            >
              <Save className="h-4 w-4" /> Lưu
            </Button>
            <Button
              variant="primary"
              onClick={approve}
              busy={busy === "approve"}
              disabled={!editable || doc.status === "indexing"}
              title="Lưu và lập chỉ mục phiên bản này"
            >
              <CheckCircle2 className="h-4 w-4" />{" "}
              {doc.status === "ready" && !dirty
                ? "Lập chỉ mục lại"
                : "Duyệt và lập chỉ mục"}
            </Button>
          </>
        )}
      </header>
      {(error || doc.error) && (
        <div className="px-4 pt-2">
          <ErrorNote error={error || doc.error} />
        </div>
      )}

      {
        <div className="flex min-h-0 flex-1">
          {showSource ? (
            <section className="w-[30%] max-w-[640px] min-w-[260px] shrink-0 border-r border-line">
              <SourcePane
                documentId={doc.id}
                currentPage={currentPage}
                canEdit={editable}
                onCollapse={() => setShowSource(false)}
                onCropped={(a) => {
                  insertAtCursor(`\n\n![Hình](asset:${a.id})\n\n`);
                  reload();
                }}
              />
            </section>
          ) : (
            <button
              type="button"
              onClick={() => setShowSource(true)}
              className="group flex w-10 shrink-0 cursor-pointer flex-col items-center gap-3 border-r border-line bg-surface py-2.5 text-ink-3 transition hover:bg-canvas hover:text-brand-700"
              title="Mở bản gốc"
              aria-label="Mở bản gốc"
            >
              <PanelLeftOpen className="h-4 w-4" />
              <span className="text-[12px] font-medium [writing-mode:vertical-rl]">
                Bản gốc{currentPage ? ` · trang ${currentPage}` : ""}
              </span>
            </button>
          )}
          <section className="flex min-w-[420px] flex-1 flex-col border-r border-line bg-surface">
            <div className="flex h-10 shrink-0 items-center gap-2 border-b border-line px-3 text-xs text-ink-3">
              <FilePenLine className="h-4 w-4" />
              <span className="font-medium text-ink-2">Nội dung</span>
              <span>Markdown{editable ? "" : " · chỉ xem"}</span>
            </div>
            <CodeMirror
              value={draft}
              height="100%"
              className="min-h-0 flex-1 text-[13px]"
              extensions={extensions}
              editable={editable}
              basicSetup={{ foldGutter: false, highlightActiveLine: true }}
              onChange={setDraft}
              onCreateEditor={(v) => {
                view.current = v;
              }}
              onUpdate={(u) => {
                if (u.selectionSet || u.docChanged) {
                  const page = pageAt(
                    u.state.doc.toString(),
                    u.state.selection.main.head,
                  );
                  setCurrentPage((p) => (p === page ? p : page));
                }
              }}
            />
          </section>
          <section className="flex w-[32%] max-w-[640px] min-w-[300px] shrink-0 flex-col bg-surface">
            <div className="flex h-10 shrink-0 border-b border-line text-sm">
              {(
                [
                  ["preview", "Xem trước", Eye],
                  [
                    "checks",
                    `Kiểm tra${warnings.length ? ` (${warnings.length})` : ""}`,
                    AlertTriangle,
                  ],
                  ["chunks", "Đoạn", ListTree],
                ] as const
              ).map(([key, label, Icon]) => (
                <button
                  key={key}
                  onClick={() => setTab(key)}
                  className={clsx(
                    "flex cursor-pointer items-center gap-1.5 px-4",
                    tab === key
                      ? "border-b-2 border-brand-600 font-medium text-brand-700"
                      : "text-ink-3 hover:text-ink-2",
                  )}
                >
                  <Icon className="h-3.5 w-3.5" /> {label}
                </button>
              ))}
            </div>
            <div className="flex-1 overflow-auto p-4">
              {tab === "preview" && <MarkdownView source={draft} />}
              {tab === "checks" && (
                <Checks
                  draft={draft}
                  warnings={warnings}
                  onWarning={jumpToWarning}
                  onJump={jumpTo}
                />
              )}
              {tab === "chunks" && <Chunks documentId={doc.id} draft={draft} />}
            </div>
          </section>
        </div>
      }
    </div>
  );
}

function Checks({
  draft,
  warnings,
  onWarning,
  onJump,
}: {
  draft: string;
  warnings: ParseWarning[];
  onWarning: (w: ParseWarning) => void;
  onJump: (index: number) => void;
}) {
  const outline = useMemo(() => {
    const items: { level: number; text: string; index: number }[] = [];
    let index = 0;
    for (const line of draft.split("\n")) {
      const m = /^(#{1,6})\s+(.*)$/.exec(line);
      if (m) items.push({ level: m[1].length, text: m[2], index });
      index += line.length + 1;
    }
    return items;
  }, [draft]);

  return (
    <div className="space-y-6 text-sm">
      <div>
        <h3 className="mb-2 font-semibold">Cảnh báo khi phân tích</h3>
        {warnings.length === 0 && (
          <p className="text-ink-3">
            Không có cảnh báo. Vẫn nên đối chiếu bản xem trước với bản gốc.
          </p>
        )}
        <ul className="space-y-1.5">
          {warnings.map((w, i) => (
            <li key={i}>
              <button
                onClick={() => onWarning(w)}
                className="w-full rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-left hover:border-amber-400"
              >
                <div className="flex items-center justify-between text-xs font-medium text-amber-900">
                  <span>{WARNING_LABELS[w.code] ?? w.code}</span>
                  {w.page && <span>trang {w.page}</span>}
                </div>
                <div className="mt-0.5 text-xs text-amber-800">{w.message}</div>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h3 className="mb-2 font-semibold">Dàn ý</h3>
        <p className="mb-2 text-xs text-ink-3">
          Cấp tiêu đề quyết định cách chia đoạn để tìm kiếm. Sửa cấp bằng cách
          thêm/bớt dấu #.
        </p>
        <ul className="space-y-0.5">
          {outline.map((h, i) => (
            <li key={i} style={{ paddingLeft: (h.level - 1) * 14 }}>
              <button
                onClick={() => onJump(h.index)}
                className="truncate text-left text-ink-2 hover:text-brand-700"
              >
                <span className="mr-1 text-xs text-ink-3">H{h.level}</span>
                {h.text}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function Chunks({ documentId, draft }: { documentId: string; draft: string }) {
  const [chunks, setChunks] = useState<ChunkPreview[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      api<ChunkPreview[]>(
        `/documents/${documentId}/chunks/preview`,
        json("POST", { draft }),
      )
        .then(setChunks)
        .catch((e) => setError((e as Error).message));
    }, 500);
    return () => clearTimeout(t);
  }, [documentId, draft]);

  if (error) return <ErrorNote error={error} />;
  if (!chunks) return <p className="text-sm text-ink-3">Đang chia đoạn…</p>;
  return (
    <div className="space-y-3">
      <p className="text-xs text-ink-3">
        {chunks.length} đoạn sẽ được lập chỉ mục. Mỗi bước nên nằm cùng ảnh minh
        họa của nó.
      </p>
      {chunks.map((c, i) => {
        const meta = c.meta as { page_start?: number; page_end?: number };
        return (
          <div key={i} className="rounded-md border border-line">
            <div className="flex justify-between border-b border-line bg-canvas px-3 py-1.5 text-xs text-ink-2">
              <span className="truncate font-medium">
                #{i + 1} {c.title || "(không có tiêu đề)"}
              </span>
              <span className="shrink-0">
                {meta.page_start
                  ? `tr. ${meta.page_start}${meta.page_end !== meta.page_start ? `–${meta.page_end}` : ""} · `
                  : ""}
                {c.content.length} ký tự
              </span>
            </div>
            <MarkdownView
              source={c.content}
              className="max-h-72 overflow-auto px-3 py-1"
            />
          </div>
        );
      })}
    </div>
  );
}
