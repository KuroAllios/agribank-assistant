"use client";

import {
  AlertTriangle,
  ArrowLeft,
  RotateCw,
  Trash2,
  Upload,
} from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useRef, useState } from "react";
import {
  Button,
  ErrorNote,
  PageHeader,
  StatusBadge,
  formatBytes,
} from "@/components/ui";
import { API, api, type Collection, type DocumentSummary } from "@/lib/api";
import { useResource } from "@/lib/use-resource";

const ACCEPT =
  ".pdf,.docx,.doc,.pptx,.ppt,.xlsx,.xls,.rtf,.odt,.html,.htm,.png,.jpg,.jpeg,.tif,.tiff,.webp";
const BUSY = new Set(["pending", "parsing", "indexing"]);

export function CollectionView() {
  const id = useSearchParams().get("id") ?? "";
  const [busyDocs, setBusyDocs] = useState(false);
  const { data: collection, error: collectionError } = useResource<Collection>(
    `/collections/${id}`,
  );
  const {
    data: docs,
    error: docsError,
    reload,
  } = useResource<DocumentSummary[]>(
    `/collections/${id}/documents`,
    busyDocs ? 2500 : undefined,
  );
  const [actionError, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [scan, setScan] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const error = actionError ?? collectionError ?? docsError;

  // Poll while something is being parsed or indexed.
  const anyBusy = !!docs?.some((d) => BUSY.has(d.status));
  if (anyBusy !== busyDocs) setBusyDocs(anyBusy);

  async function upload(files: FileList | File[]) {
    if (!files.length) return;
    setUploading(true);
    setError(null);
    try {
      const form = new FormData();
      for (const f of Array.from(files)) form.append("files", f);
      if (scan) form.append("scan", "true");
      const res = await fetch(`${API}/collections/${id}/documents`, {
        method: "POST",
        body: form,
      });
      if (!res.ok)
        throw new Error(
          (await res.json().catch(() => ({}))).detail ?? res.statusText,
        );
      reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setUploading(false);
      if (input.current) input.current.value = "";
    }
  }

  async function act(doc: DocumentSummary, action: "reparse" | "delete") {
    const question =
      action === "delete"
        ? `Xóa "${doc.filename}" và chỉ mục tìm kiếm của tài liệu?`
        : `Phân tích lại "${doc.filename}"? Các chỉnh sửa khi rà soát sẽ bị ghi đè.`;
    if (!confirm(question)) return;
    try {
      await api(
        action === "delete"
          ? `/documents/${doc.id}`
          : `/documents/${doc.id}/reparse`,
        {
          method: action === "delete" ? "DELETE" : "POST",
        },
      );
      reload();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div
      className="flex h-full flex-col overflow-auto"
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        if (collection?.can_manage) upload(e.dataTransfer.files);
      }}
    >
      <PageHeader
        title={
          <span className="flex items-center gap-2">
            <Link href="/collections" className="text-ink-3 hover:text-ink-2">
              <ArrowLeft className="h-4 w-4" />
            </Link>
            {collection?.name ?? "…"}
          </span>
        }
        subtitle={
          collection?.description ||
          (collection?.require_review
            ? "Tài liệu được rà soát trước khi lập chỉ mục"
            : undefined)
        }
        actions={
          collection?.can_manage && (
            <>
              <input
                ref={input}
                type="file"
                multiple
                accept={ACCEPT}
                hidden
                onChange={(e) => e.target.files && upload(e.target.files)}
              />
              <label className="flex cursor-pointer items-center gap-2 text-[13px] text-ink-2 select-none">
                <input
                  type="checkbox"
                  checked={scan}
                  onChange={(e) => setScan(e.target.checked)}
                  className="h-4 w-4 accent-brand-600"
                />
                Tài liệu scan
              </label>
              <Button
                variant="primary"
                busy={uploading}
                onClick={() => input.current?.click()}
              >
                <Upload className="h-4 w-4" /> Tải lên
              </Button>
            </>
          )
        }
      />
      <div className="space-y-4 p-6">
        <ErrorNote error={error} />
        {scan && collection?.can_manage && (
          <p className="rounded-lg border border-line bg-canvas px-3.5 py-2.5 text-[12.5px] text-ink-2">
            Tài liệu scan được đọc từng trang bằng mô hình VLM (dots.ocr, chọn
            trong Cài đặt), có thể mất vài phút.
          </p>
        )}
        {dragging && collection?.can_manage && (
          <div className="rounded-lg border-2 border-dashed border-brand-500 bg-brand-50 p-8 text-center text-sm text-brand-700">
            Thả tệp để tải lên
          </div>
        )}
        {docs && docs.length === 0 && (
          <div className="rounded-lg border border-dashed border-line-strong bg-surface p-10 text-center text-sm text-ink-3">
            Chưa có tài liệu. Tải lên PDF, Word (.docx/.doc), PowerPoint, Excel,
            HTML hoặc ảnh, hoặc kéo thả tệp vào đây.
          </div>
        )}
        {docs && docs.length > 0 && (
          <table className="w-full overflow-hidden rounded-lg border border-line bg-surface text-sm">
            <thead className="bg-canvas text-left text-xs uppercase tracking-wide text-ink-3">
              <tr>
                <th className="px-4 py-2">Tài liệu</th>
                <th className="px-4 py-2">Trạng thái</th>
                <th className="px-4 py-2">Số trang</th>
                <th className="px-4 py-2">Kiểm tra</th>
                <th className="px-4 py-2">Rà soát</th>
                <th className="px-4 py-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {docs.map((d) => (
                <tr key={d.id} className="hover:bg-canvas">
                  <td className="max-w-md px-4 py-2">
                    <Link
                      href={`/document/?id=${d.id}`}
                      className="font-medium text-ink hover:text-brand-700"
                    >
                      {d.title || d.filename}
                    </Link>
                    <div className="truncate text-xs text-ink-3">
                      {d.filename} · {formatBytes(d.size_bytes)}
                    </div>
                    {d.error && (
                      <div className="mt-1 line-clamp-2 text-xs text-red-700">
                        {d.error}
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-2">
                    <StatusBadge status={d.status} />
                  </td>
                  <td className="px-4 py-2 text-ink-2">{d.pages || "—"}</td>
                  <td className="px-4 py-2">
                    {d.warnings > 0 ? (
                      <span className="inline-flex items-center gap-1 text-amber-700">
                        <AlertTriangle className="h-3.5 w-3.5" />
                        {d.warnings}
                      </span>
                    ) : d.status === "review" || d.status === "ready" ? (
                      <span className="text-emerald-700">Đạt</span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-4 py-2 text-xs text-ink-3">
                    {d.reviewed_at ? (
                      <>
                        {d.reviewed_by}
                        <br />
                        {new Date(d.reviewed_at).toLocaleString("vi-VN")}
                      </>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-4 py-2 text-right">
                    {collection?.can_manage && (
                      <div className="flex justify-end gap-1">
                        <Button
                          variant="ghost"
                          title="Phân tích lại"
                          onClick={() => act(d, "reparse")}
                          disabled={BUSY.has(d.status)}
                        >
                          <RotateCw className="h-3.5 w-3.5" />
                        </Button>
                        <Button
                          variant="ghost"
                          title="Xóa"
                          onClick={() => act(d, "delete")}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
