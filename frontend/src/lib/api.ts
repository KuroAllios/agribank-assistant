// Client-side API helpers. The local API serves this app and its endpoints under /api.

export const API = "/api";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function errorMessage(res: Response): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail))
      return body.detail
        .map((d: { msg: string }) => d.msg.replace(/^Value error, /, ""))
        .join("; ");
  } catch {
    /* not JSON */
  }
  return `${res.status} ${res.statusText}`;
}

/** No session cookie: the window was not opened by the desktop app (or the app restarted). */
export function redirectToLogin(): never {
  throw new ApiError(
    401,
    "Phiên làm việc đã hết. Đóng cửa sổ này và mở lại ứng dụng từ biểu tượng trên máy.",
  );
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API}${path}`, { cache: "no-store", ...init });
  if (res.status === 401) redirectToLogin();
  if (!res.ok) throw new ApiError(res.status, await errorMessage(res));
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export function json(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  };
}

/** `asset:<uuid>` references in Markdown -> image URL served through the proxy. */
export function assetUrl(ref: string): string {
  return ref.startsWith("asset:") ? `${API}/assets/${ref.slice(6)}` : ref;
}

// --- Types (mirror the FastAPI response models) ---

export const KIND_LABELS: Record<Collection["kind"], string> = {
  manuals: "Hướng dẫn sử dụng",
  docs: "Quy trình, tài liệu",
  code: "Mã nguồn",
};

export type Collection = {
  id: string;
  name: string;
  description: string;
  kind: "docs" | "manuals" | "code";
  allowed_groups: string[];
  require_review: boolean;
  created_by: string;
  created_at: string;
  document_count: number;
  can_manage: boolean;
};

export type DocStatus =
  "pending" | "parsing" | "review" | "indexing" | "ready" | "failed";

export type DocumentSummary = {
  id: string;
  collection_id: string;
  filename: string;
  title: string;
  status: DocStatus;
  error: string | null;
  size_bytes: number;
  chunk_count: number;
  pages: number | null;
  warnings: number;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
};

export type Asset = {
  id: string;
  page: number | null;
  bbox: number[] | null;
  width: number;
  height: number;
  caption: string;
  inline: boolean;
  origin: string;
};

export type ParseWarning = {
  code: string;
  message: string;
  page: number | null;
  ref: string | null;
};

export type ParseReport = {
  route?: string;
  pages?: number;
  seconds?: number;
  toc_entries?: number;
  figures?: number;
  icons?: number;
  tables?: {
    key: string;
    page: number | null;
    bbox: number[] | null;
    rows: number;
    cols: number;
    merged: boolean;
  }[];
  warnings?: ParseWarning[];
};

export type DocumentDetail = DocumentSummary & {
  draft: string | null;
  parse_report: ParseReport;
  assets: Asset[];
  can_manage: boolean;
  has_preview: boolean;
};

export type ChunkPreview = {
  title: string;
  content: string;
  meta: Record<string, unknown>;
};
