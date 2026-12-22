"use client";

import clsx from "clsx";
import { Crop, PanelLeftClose } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { API, api, type Asset, json } from "@/lib/api";

type Rect = { page: number; x0: number; y0: number; x1: number; y1: number };

/**
 * The original document, page by page. Follows the editor (current page), and in crop mode
 * lets the reviewer draw a box on a page to create a figure from that region.
 */
export function SourcePane({
  documentId,
  currentPage,
  canEdit,
  onCropped,
  onCollapse,
}: {
  documentId: string;
  currentPage: number | null;
  canEdit: boolean;
  onCropped: (asset: Asset) => void;
  onCollapse: () => void;
}) {
  const [pages, setPages] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cropMode, setCropMode] = useState(false);
  const [rect, setRect] = useState<Rect | null>(null);
  const [busy, setBusy] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api<{ pages: number }>(`/documents/${documentId}/pages`)
      .then((r) => setPages(r.pages))
      .catch((e) => setError((e as Error).message));
  }, [documentId]);

  useEffect(() => {
    if (!currentPage || !scroller.current) return;
    const el = scroller.current.querySelector<HTMLElement>(
      `[data-page="${currentPage}"]`,
    );
    el?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [currentPage]);

  function point(e: React.MouseEvent<HTMLDivElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    return {
      x: Math.min(Math.max((e.clientX - box.left) / box.width, 0), 1),
      y: Math.min(Math.max((e.clientY - box.top) / box.height, 0), 1),
    };
  }

  async function finishCrop(r: Rect) {
    const bbox = [
      Math.min(r.x0, r.x1),
      Math.min(r.y0, r.y1),
      Math.max(r.x0, r.x1),
      Math.max(r.y0, r.y1),
    ];
    if (bbox[2] - bbox[0] < 0.02 || bbox[3] - bbox[1] < 0.02) {
      setRect(null);
      return;
    }
    setBusy(true);
    try {
      const asset = await api<Asset>(
        `/documents/${documentId}/crops`,
        json("POST", { page: r.page, bbox }),
      );
      onCropped(asset);
      setCropMode(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      setRect(null);
    }
  }

  if (error) {
    return <div className="p-4 text-sm text-ink-3">{error}</div>;
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-10 shrink-0 items-center gap-1 border-b border-line bg-surface px-2 text-xs text-ink-3">
        <button
          type="button"
          onClick={onCollapse}
          className="cursor-pointer rounded p-1.5 hover:bg-canvas hover:text-ink-2"
          title="Thu gọn bản gốc"
          aria-label="Thu gọn bản gốc"
        >
          <PanelLeftClose className="h-4 w-4" />
        </button>
        <span className="flex-1 font-medium text-ink-2">
          Bản gốc
          <span className="font-normal text-ink-3">
            {pages ? ` · ${pages} trang` : ""}
          </span>
        </span>
        {canEdit && (
          <button
            onClick={() => setCropMode((v) => !v)}
            className={clsx(
              "inline-flex items-center gap-1 rounded px-2 py-1",
              cropMode ? "bg-brand-600 text-white" : "hover:bg-canvas",
            )}
            title="Khoanh vùng trên trang để chèn làm hình tại vị trí con trỏ"
          >
            <Crop className="h-3.5 w-3.5" />{" "}
            {busy ? "Đang cắt…" : cropMode ? "Khoanh vùng…" : "Cắt hình"}
          </button>
        )}
      </div>
      <div
        ref={scroller}
        className="flex-1 space-y-3 overflow-auto bg-line p-3"
      >
        {pages !== null &&
          Array.from({ length: pages }, (_, i) => i + 1).map((n) => (
            <div key={n} data-page={n} className="relative">
              <div className="mb-1 text-[11px] text-ink-2">Trang {n}</div>
              <div
                className={clsx(
                  "relative select-none bg-surface shadow",
                  cropMode && "cursor-crosshair",
                  currentPage === n && "ring-2 ring-brand-500",
                )}
                onMouseDown={(e) => {
                  if (!cropMode) return;
                  const p = point(e);
                  setRect({ page: n, x0: p.x, y0: p.y, x1: p.x, y1: p.y });
                }}
                onMouseMove={(e) => {
                  if (!cropMode || !rect || rect.page !== n) return;
                  const p = point(e);
                  setRect({ ...rect, x1: p.x, y1: p.y });
                }}
                onMouseUp={() => rect && rect.page === n && finishCrop(rect)}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={`${API}/documents/${documentId}/pages/${n}`}
                  alt={`Trang ${n}`}
                  loading="lazy"
                  draggable={false}
                  className="block w-full"
                />
                {rect && rect.page === n && (
                  <div
                    className="pointer-events-none absolute border-2 border-brand-600 bg-brand-500/10"
                    style={{
                      left: `${Math.min(rect.x0, rect.x1) * 100}%`,
                      top: `${Math.min(rect.y0, rect.y1) * 100}%`,
                      width: `${Math.abs(rect.x1 - rect.x0) * 100}%`,
                      height: `${Math.abs(rect.y1 - rect.y0) * 100}%`,
                    }}
                  />
                )}
              </div>
            </div>
          ))}
      </div>
    </div>
  );
}
