"use client";

import clsx from "clsx";
import {
  Copy,
  Download,
  ExternalLink,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Field, TextInput } from "@/components/form";
import { Button, ErrorNote, PageHeader } from "@/components/ui";
import { API, api, json } from "@/lib/api";
import { useResource } from "@/lib/use-resource";

type Model = {
  id: string;
  kind: "chat" | "embedding";
  loaded: boolean | null;
  context: number | null;
  vision: boolean;
};

type Config = {
  chat_provider: "server" | "chatgpt";
  llm_base_url: string;
  llm_api_key: string;
  embedding_base_url: string;
  embedding_api_key: string;
  chat_model: string;
  embedding_model: string;
  ocr_model: string;
  ocr_base_url: string;
  docling_url: string;
  docling_api_key: string;
};

type Server = {
  server: string;
  reachable: boolean;
  error: string;
  models: Model[];
};

type ChatGPT = {
  state: "" | "waiting" | "signed_in" | "error";
  user_code?: string;
  verification_url?: string;
  error?: string;
  email?: string;
};

type Status = {
  config: Config;
  llm_base_url: string;
  server: Server;
  embedding_server: Server;
  chatgpt: ChatGPT;
  chat_model: string;
  chat_error: string;
  embedding_model: string;
  embedding_error: string;
  index: {
    index_model: string | null;
    index_dim: number;
    current_model: string | null;
    reindex_needed: boolean;
  };
  reindex: { running: boolean; done: number; error: string };
  parsing: { docling_url: string; docling_error: string; ocr: string };
};

const SERVERS: Record<string, string> = {
  lmstudio: "LM Studio",
  ollama: "Ollama",
  openrouter: "OpenRouter",
  openai: "OpenAI-compatible",
  chatgpt: "ChatGPT",
};

const PRESETS = [
  ["LM Studio", "http://127.0.0.1:1234/v1"],
  ["Ollama", "http://127.0.0.1:11434/v1"],
  ["llama.cpp", "http://127.0.0.1:8080/v1"],
  ["OpenRouter", "https://openrouter.ai/api/v1"],
  ["OpenAI", "https://api.openai.com/v1"],
] as const;

const EXTERNAL_NOTE =
  "Lưu ý: khi sử dụng mô hình bên ngoài, hạn chế gửi các dữ liệu nhạy cảm lên internet theo Quy chế 3896.";

const isLocal = (url: string) =>
  /\/\/(127\.0\.0\.1|localhost|\[::1\])[:/]/.test(url + "/");

export function SettingsView() {
  const [fresh, setFresh] = useState(0);
  const { data, error, reload } = useResource<Status>(
    `/system/status?fresh=${fresh > 0}`,
  );
  const [form, setForm] = useState<Config | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [login, setLogin] = useState<ChatGPT | null>(null);
  const [loginError, setLoginError] = useState<string | null>(null);

  // Poll while a rebuild runs.
  useEffect(() => {
    if (!data?.reindex.running) return;
    const t = setInterval(reload, 2000);
    return () => clearInterval(t);
  }, [data?.reindex.running, reload]);

  // Poll while waiting for the ChatGPT sign-in to be approved in the browser.
  useEffect(() => {
    if (login?.state !== "waiting") return;
    const t = setInterval(async () => {
      const st = await api<ChatGPT>("/system/chatgpt");
      if (st.state !== "waiting") {
        setLogin(st);
        setFresh((n) => n + 1);
      }
    }, 3000);
    return () => clearInterval(t);
  }, [login?.state]);

  const cfg = form ?? data?.config ?? null;
  const set =
    (k: keyof Config) =>
    (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      cfg && setForm({ ...cfg, [k]: e.target.value });

  const submit = async (next: Config) => {
    setSaving(true);
    setSaveError(null);
    try {
      await api("/system/config", json("PUT", next));
      setForm(null);
      setFresh((n) => n + 1);
    } catch (err) {
      setSaveError((err as Error).message);
    } finally {
      setSaving(false);
    }
  };
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (cfg) await submit(cfg);
  };

  const startLogin = async () => {
    setLoginError(null);
    try {
      setLogin(await api<ChatGPT>("/system/chatgpt/login", { method: "POST" }));
    } catch (err) {
      setLoginError((err as Error).message);
    }
  };
  const logout = async () => {
    setLogin(await api<ChatGPT>("/system/chatgpt/logout", { method: "POST" }));
    setFresh((n) => n + 1);
  };

  const chatgpt = login ?? data?.chatgpt;
  const chats = (data?.server.models ?? []).filter((m) => m.kind === "chat");
  const embeds = (data?.embedding_server.models ?? []).filter(
    (m) => m.kind === "embedding",
  );
  const separateEmbed = !!cfg?.embedding_base_url;
  const listed = [
    ...(data?.server.models ?? []),
    ...(separateEmbed ? embeds : []),
  ];

  return (
    <div className="flex h-full flex-col">
      <PageHeader title="Cài đặt" />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-3xl flex-col gap-5 px-6 py-6">
          <ErrorNote error={error} />

          {data && cfg && (
            <Card
              title="Hỏi đáp"
              action={
                <Button
                  variant="ghost"
                  onClick={() => setFresh((n) => n + 1)}
                  title="Kiểm tra lại"
                >
                  <RefreshCw className="h-4 w-4" />
                </Button>
              }
            >
              <div className="mb-4 inline-flex rounded-lg bg-canvas p-0.5 ring-1 ring-line">
                {(
                  [
                    ["server", "Máy chủ mô hình"],
                    ["chatgpt", "Tài khoản ChatGPT"],
                  ] as const
                ).map(([v, label]) => (
                  <button
                    key={v}
                    type="button"
                    onClick={() =>
                      setForm({ ...cfg, chat_provider: v, chat_model: "" })
                    }
                    className={clsx(
                      "cursor-pointer rounded-md px-3 py-1.5 text-[13px] transition",
                      cfg.chat_provider === v
                        ? "bg-surface font-medium text-ink shadow-soft"
                        : "text-ink-3 hover:text-ink",
                    )}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <StatusLine server={data.server} kind="chat" />
              {(cfg.chat_provider === "chatgpt" ||
                !isLocal(cfg.llm_base_url)) && <ExternalNote />}

              <form onSubmit={save} className="flex flex-col gap-4">
                {cfg.chat_provider === "server" ? (
                  <ServerFields
                    url={cfg.llm_base_url}
                    apiKey={cfg.llm_api_key}
                    onUrl={(v) => setForm({ ...cfg, llm_base_url: v })}
                    onKey={(v) => setForm({ ...cfg, llm_api_key: v })}
                    id="chat"
                  />
                ) : (
                  <ChatGPTPanel
                    state={chatgpt}
                    error={loginError}
                    onLogin={startLogin}
                    onLogout={logout}
                  />
                )}
                <Field label="Mô hình hỏi đáp" htmlFor="s-chat">
                  <ModelSelect
                    id="s-chat"
                    value={cfg.chat_model}
                    models={chats}
                    auto={
                      cfg.chat_provider === "chatgpt" ||
                      data.server.server === "lmstudio" ||
                      data.server.server === "ollama" ||
                      isLocal(cfg.llm_base_url)
                    }
                    onChange={set("chat_model")}
                  />
                </Field>
                <ErrorNote error={saveError || data.chat_error} />
                <div className="flex justify-end">
                  <Button
                    type="submit"
                    variant="primary"
                    busy={saving}
                    disabled={!form}
                  >
                    Lưu
                  </Button>
                </div>
              </form>
            </Card>
          )}

          {data && cfg && (
            <Card title="Embedding">
              <StatusLine server={data.embedding_server} kind="embedding" />
              {!isLocal(cfg.embedding_base_url || cfg.llm_base_url) &&
                (cfg.embedding_base_url || cfg.chat_provider === "server") && (
                  <ExternalNote />
                )}
              <form onSubmit={save} className="flex flex-col gap-4">
                {cfg.chat_provider === "server" && (
                  <label className="flex cursor-pointer items-center gap-2 text-[13px]">
                    <input
                      type="checkbox"
                      checked={!separateEmbed}
                      onChange={(e) =>
                        setForm({
                          ...cfg,
                          embedding_base_url: e.target.checked
                            ? ""
                            : "http://127.0.0.1:1234/v1",
                          embedding_api_key: "",
                          embedding_model: "",
                        })
                      }
                      className="h-4 w-4 accent-brand-600"
                    />
                    Dùng máy chủ hỏi đáp
                  </label>
                )}
                {(separateEmbed || cfg.chat_provider === "chatgpt") && (
                  <ServerFields
                    url={cfg.embedding_base_url}
                    apiKey={cfg.embedding_api_key}
                    onUrl={(v) =>
                      setForm({
                        ...cfg,
                        embedding_base_url: v,
                        embedding_model: "",
                      })
                    }
                    onKey={(v) => setForm({ ...cfg, embedding_api_key: v })}
                    id="embed"
                    embedding
                  />
                )}
                <Field label="Mô hình embedding" htmlFor="s-embed">
                  <ModelSelect
                    id="s-embed"
                    value={cfg.embedding_model}
                    models={embeds}
                    auto={
                      data.embedding_server.server === "lmstudio" ||
                      data.embedding_server.server === "ollama" ||
                      isLocal(cfg.embedding_base_url || cfg.llm_base_url)
                    }
                    onChange={set("embedding_model")}
                  />
                </Field>
                <ErrorNote error={data.embedding_error} />
                <div className="flex justify-end">
                  <Button
                    type="submit"
                    variant="primary"
                    busy={saving}
                    disabled={!form}
                  >
                    Lưu
                  </Button>
                </div>
              </form>
            </Card>
          )}

          {data && listed.length > 0 && listed.length <= 40 && (
            <Card title="Mô hình trên máy chủ">
              <ul className="divide-y divide-line text-[13px]">
                {listed.map((m) => (
                  <li
                    key={m.kind + m.id}
                    className="flex items-center gap-3 py-2"
                  >
                    <span className="min-w-0 flex-1 truncate font-mono text-[12.5px]">
                      {m.id}
                    </span>
                    <span className="text-[12px] text-ink-3">
                      {m.kind === "embedding"
                        ? "embedding"
                        : m.vision
                          ? "hỏi đáp, ảnh"
                          : "hỏi đáp"}
                      {m.context ? ` · ${Math.round(m.context / 1024)}k` : ""}
                    </span>
                    {m.loaded !== null && (
                      <span
                        className={clsx(
                          "rounded-md px-1.5 py-0.5 text-[11px]",
                          m.loaded
                            ? "bg-emerald-50 text-emerald-700"
                            : "bg-canvas text-ink-3",
                        )}
                      >
                        {m.loaded ? "đang tải sẵn" : "chưa tải"}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </Card>
          )}

          {data && (
            <Card title="Chỉ mục tìm kiếm">
              <p className="text-[13px] text-ink-2">
                {data.index.index_model
                  ? `${data.index.index_model} · ${data.index.index_dim} chiều`
                  : "Chưa có tài liệu."}
              </p>
              {data.index.reindex_needed && !data.reindex.running && (
                <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-[13px] text-amber-900">
                  Đã đổi mô hình embedding, cần lập chỉ mục lại.
                </div>
              )}
              {(data.index.reindex_needed || data.reindex.running) && (
                <div className="mt-3 flex items-center gap-3">
                  <Button
                    variant="primary"
                    busy={data.reindex.running}
                    onClick={async () => {
                      await api("/system/reindex", { method: "POST" });
                      reload();
                    }}
                  >
                    {data.reindex.running
                      ? `Đang lập chỉ mục… ${data.reindex.done}`
                      : "Lập chỉ mục lại"}
                  </Button>
                </div>
              )}
              <ErrorNote error={data.reindex.error} />
            </Card>
          )}

          {data && cfg && (
            <Card title="Đọc tài liệu">
              <div className="mb-4 flex items-start gap-3">
                <Dot ok={!data.parsing.docling_error} />
                <div className="min-w-0 flex-1 text-[13px]">
                  {!data.parsing.docling_error ? (
                    <span className="text-ink">
                      {/127\.0\.0\.1|localhost/.test(data.parsing.docling_url)
                        ? "Đang chạy trên máy này"
                        : `Đang chạy tại ${data.parsing.docling_url}`}
                      {" · Scan: "}
                      {data.parsing.ocr === "docling"
                        ? "OCR của Docling"
                        : `VLM ${data.parsing.ocr}`}
                    </span>
                  ) : (
                    <>
                      <span className="text-ink">
                        {data.parsing.docling_error === "Chưa cài"
                          ? "Chưa cài Agribank Docling"
                          : data.parsing.docling_error}
                      </span>
                      <p className="mt-1 text-ink-3">
                        Cài Agribank Docling hoặc nhập địa chỉ máy chủ Docling.
                      </p>
                    </>
                  )}
                </div>
              </div>
              <form onSubmit={save} className="flex flex-col gap-4">
                <div className="grid grid-cols-[1fr_200px] gap-3">
                  <Field label="Địa chỉ Docling" htmlFor="s-docling">
                    <TextInput
                      id="s-docling"
                      placeholder="Để trống nếu cài trên máy này"
                      value={cfg.docling_url}
                      onChange={set("docling_url")}
                    />
                  </Field>
                  <Field label="Khóa (nếu có)" htmlFor="s-docling-key">
                    <TextInput
                      id="s-docling-key"
                      type="password"
                      value={cfg.docling_api_key}
                      onChange={set("docling_api_key")}
                    />
                  </Field>
                </div>
                <div className="grid grid-cols-[200px_1fr] gap-3">
                  <Field label="Mô hình VLM cho scan" htmlFor="s-ocr-model">
                    <TextInput
                      id="s-ocr-model"
                      placeholder="dots.ocr"
                      value={cfg.ocr_model}
                      onChange={set("ocr_model")}
                    />
                  </Field>
                  <Field label="Máy chủ VLM" htmlFor="s-ocr-url">
                    <TextInput
                      id="s-ocr-url"
                      placeholder="Để trống: dùng máy chủ hỏi đáp trên máy này"
                      value={cfg.ocr_base_url}
                      onChange={set("ocr_base_url")}
                    />
                  </Field>
                </div>
                <p className="-mt-2 text-[12px] text-ink-3">
                  Dùng khi tải lên với &quot;Tài liệu scan&quot;. Docling gọi
                  máy chủ này, nên địa chỉ phải truy cập được từ máy chạy
                  Docling.
                </p>
                <div className="flex justify-end">
                  <Button
                    type="submit"
                    variant="primary"
                    busy={saving}
                    disabled={!form}
                  >
                    Lưu
                  </Button>
                </div>
              </form>
            </Card>
          )}

          <Card title="Nhật ký">
            <div className="flex items-center justify-between gap-4">
              <p className="text-[13px] text-ink-3">
                Khi gặp lỗi, tải nhật ký và gửi cho người hỗ trợ. Khóa API và
                mật khẩu đã được xóa khỏi tệp.
              </p>
              <a
                href={`${API}/system/logs`}
                download
                className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 text-[13px] font-medium text-ink transition hover:border-brand-300 hover:text-brand-700"
              >
                <Download className="h-3.5 w-3.5" />
                Tải nhật ký
              </a>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

function Card({
  title,
  action,
  children,
}: {
  title: string;
  action?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-2xl border border-line bg-surface px-5 py-4 shadow-soft">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-[12px] font-semibold tracking-wider text-ink-3 uppercase">
          {title}
        </h2>
        {action}
      </div>
      {children}
    </section>
  );
}

function ExternalNote() {
  return (
    <div className="mb-4 flex gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-amber-900">
      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
      <span>{EXTERNAL_NOTE}</span>
    </div>
  );
}

function StatusLine({
  server,
  kind,
}: {
  server: Server;
  kind: "chat" | "embedding";
}) {
  const n = server.models.filter((m) => m.kind === kind).length;
  return (
    <div className="mb-4 flex items-start gap-3">
      <Dot ok={server.reachable} />
      <div className="min-w-0 flex-1 text-[13px]">
        {server.reachable ? (
          <span className="text-ink">
            Đã kết nối {SERVERS[server.server] ?? server.server} · {n} mô hình{" "}
            {kind === "chat" ? "hỏi đáp" : "embedding"}
          </span>
        ) : (
          <span className="text-ink">{server.error || "Chưa kết nối"}</span>
        )}
      </div>
    </div>
  );
}

function ServerFields({
  id,
  url,
  apiKey,
  onUrl,
  onKey,
  embedding,
}: {
  id: string;
  url: string;
  apiKey: string;
  onUrl: (v: string) => void;
  onKey: (v: string) => void;
  embedding?: boolean;
}) {
  const presets = embedding
    ? PRESETS.filter(([n]) => n !== "llama.cpp")
    : PRESETS;
  return (
    <>
      <div className="grid grid-cols-[1fr_220px] gap-3">
        <Field label="Địa chỉ máy chủ" htmlFor={`s-${id}-url`}>
          <TextInput
            id={`s-${id}-url`}
            required
            value={url}
            onChange={(e) => onUrl(e.target.value)}
          />
        </Field>
        <Field label="Khóa API" htmlFor={`s-${id}-key`}>
          <TextInput
            id={`s-${id}-key`}
            type="password"
            autoComplete="off"
            placeholder={isLocal(url) ? "Không cần" : "sk-…"}
            value={apiKey}
            onChange={(e) => onKey(e.target.value)}
          />
        </Field>
      </div>
      <div className="-mt-2 flex flex-wrap gap-2">
        {presets.map(([name, preset]) => (
          <button
            key={name}
            type="button"
            onClick={() => onUrl(preset)}
            className={clsx(
              "cursor-pointer rounded-md px-2 py-1 text-[12px] ring-1 ring-line transition hover:bg-canvas",
              url === preset && "bg-brand-50 text-brand-700 ring-brand-200",
            )}
          >
            {name}
          </button>
        ))}
      </div>
    </>
  );
}

function ChatGPTPanel({
  state,
  error,
  onLogin,
  onLogout,
}: {
  state: ChatGPT | undefined;
  error: string | null;
  onLogin: () => void;
  onLogout: () => void;
}) {
  if (state?.state === "signed_in")
    return (
      <div className="flex items-center gap-3 rounded-xl bg-canvas px-4 py-3 text-[13px]">
        <span className="min-w-0 flex-1">
          Đã đăng nhập{state.email ? `: ${state.email}` : ""}
        </span>
        <Button variant="ghost" onClick={onLogout}>
          Đăng xuất
        </Button>
      </div>
    );
  if (state?.state === "waiting")
    return (
      <div className="rounded-xl bg-canvas px-4 py-3 text-[13px]">
        <p>
          Mở{" "}
          <a
            href={state.verification_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-brand-700 underline"
          >
            {state.verification_url}
            <ExternalLink className="h-3 w-3" />
          </a>{" "}
          và nhập mã:
        </p>
        <div className="mt-2 flex items-center gap-2">
          <code className="rounded-lg bg-surface px-3 py-1.5 font-mono text-[18px] tracking-widest ring-1 ring-line">
            {state.user_code}
          </code>
          <Button
            variant="ghost"
            title="Chép mã"
            onClick={() => navigator.clipboard.writeText(state.user_code ?? "")}
          >
            <Copy className="h-4 w-4" />
          </Button>
          <span className="text-ink-3">Đang chờ…</span>
        </div>
      </div>
    );
  return (
    <div className="flex flex-col gap-2">
      <div>
        <Button type="button" variant="primary" onClick={onLogin}>
          Đăng nhập ChatGPT
        </Button>
      </div>
      <ErrorNote error={error || state?.error} />
    </div>
  );
}

function Dot({ ok }: { ok: boolean }) {
  return (
    <span
      className={clsx(
        "mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full",
        ok ? "bg-emerald-500" : "bg-amber-500",
      )}
    />
  );
}

function ModelSelect({
  id,
  value,
  models,
  auto,
  onChange,
}: {
  id: string;
  value: string;
  models: Model[];
  auto: boolean;
  onChange: (
    e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>,
  ) => void;
}) {
  const ids = models.map((m) => m.id);
  if (ids.length > 100)
    return (
      <>
        <TextInput
          id={id}
          list={`${id}-list`}
          placeholder={`Tìm trong ${ids.length} mô hình`}
          value={value}
          onChange={onChange}
        />
        <datalist id={`${id}-list`}>
          {ids.map((m) => (
            <option key={m} value={m} />
          ))}
        </datalist>
      </>
    );
  return (
    <select
      id={id}
      value={value}
      onChange={onChange}
      className="w-full rounded-lg border border-line bg-surface px-3 py-2 text-[13.5px] shadow-soft focus:border-brand-300 focus:ring-4 focus:ring-brand-100/70 focus:outline-none"
    >
      <option value="">
        {auto
          ? `Tự chọn${models[0] ? ` (${models[0].id})` : ""}`
          : "— Chọn mô hình —"}
      </option>
      {value && !ids.includes(value) && (
        <option value={value}>{value} (không có trên máy chủ)</option>
      )}
      {ids.map((m) => (
        <option key={m} value={m}>
          {m}
        </option>
      ))}
    </select>
  );
}
