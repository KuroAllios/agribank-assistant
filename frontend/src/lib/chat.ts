// Chat API: conversations and the streaming endpoint (Server-Sent Events over fetch).

import { API, ApiError, api, redirectToLogin } from "@/lib/api";

export type Source = {
  n: number;
  chunk_id: string;
  document_id: string;
  collection_id: string;
  document_title: string;
  filename: string;
  title: string;
  page_start: number | null;
  page_end: number | null;
  content: string;
  asset_ids: string[];
};

/** A form the answer recommends; `tag` is how the answer refers to it ([F1]). */
export type FormRef = {
  id: string;
  code: string;
  title: string;
  filename: string;
  tag: string;
};

export type ChatMessage = {
  id: string;
  /** React key; stays the same when a streamed message gets its server id. */
  key?: string;
  /** Show the entrance animation (messages added in this view, not loaded ones). */
  fresh?: boolean;
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  forms?: FormRef[];
  created_at: string;
  error?: string;
  streaming?: boolean;
};

export type ConversationSummary = {
  id: string;
  title: string;
  collection_ids: string[];
  model: string | null;
  created_at: string;
  updated_at: string;
};

export type ConversationDetail = ConversationSummary & {
  messages: ChatMessage[];
};

export type Models = {
  default: string | null;
  models: string[];
  descriptions?: Record<string, string>;
  /** Answers come from outside this PC (OpenRouter, OpenAI, ChatGPT…). */
  external?: boolean;
};

type StreamHandlers = {
  onMeta: (m: {
    conversation_id: string;
    title: string;
    sources: Source[];
  }) => void;
  onDelta: (text: string) => void;
  onError: (detail: string) => void;
  onForms: (forms: FormRef[]) => void;
  onDone: (m: { message_id: string }) => void;
};

/** POST /chat and dispatch the SSE events as they arrive. Resolves when the stream ends. */
export async function streamChat(
  body: {
    message: string;
    conversation_id?: string;
    collection_ids: string[];
    model?: string;
  },
  handlers: StreamHandlers,
  signal: AbortSignal,
): Promise<void> {
  const res = await fetch(`${API}/chat`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      accept: "text/event-stream",
    },
    body: JSON.stringify(body),
    signal,
  });
  if (res.status === 401) redirectToLogin();
  if (!res.ok || !res.body) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const j = await res.json();
      if (typeof j.detail === "string") detail = j.detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, detail);
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += value;
    let sep: number;
    while ((sep = buf.indexOf("\n\n")) >= 0) {
      const frame = buf.slice(0, sep);
      buf = buf.slice(sep + 2);
      let event = "message";
      let data = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7);
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      if (!data) continue;
      const payload = JSON.parse(data);
      if (event === "meta") handlers.onMeta(payload);
      else if (event === "delta") handlers.onDelta(payload.t);
      else if (event === "error") handlers.onError(payload.detail);
      else if (event === "forms") handlers.onForms(payload.forms);
      else if (event === "done") handlers.onDone(payload);
    }
  }
}

// "New chat" while already on "/" (first answer still streaming): the link alone would not
// remount the page, so the chat view listens for this and resets itself.
const NEW_CHAT = "chat:new";
export const requestNewChat = () => window.dispatchEvent(new Event(NEW_CHAT));
export function onNewChat(fn: () => void): () => void {
  window.addEventListener(NEW_CHAT, fn);
  return () => window.removeEventListener(NEW_CHAT, fn);
}

// The sidebar's conversation list listens for this to refresh.
const CHANGED = "conversations:changed";
export const notifyConversationsChanged = () =>
  window.dispatchEvent(new Event(CHANGED));
export function onConversationsChanged(fn: () => void): () => void {
  window.addEventListener(CHANGED, fn);
  return () => window.removeEventListener(CHANGED, fn);
}

/** A conversation just streamed on the new-chat page, handed to /chat/[id] to avoid a refetch flash. */
export const conversationCache = new Map<string, ConversationDetail>();

export const deleteConversation = (id: string) =>
  api<void>(`/conversations/${id}`, { method: "DELETE" });

const KNOWLEDGE_KEY = "chat.collections";
export function loadKnowledge(): string[] | null {
  try {
    const raw = localStorage.getItem(KNOWLEDGE_KEY);
    return raw ? (JSON.parse(raw) as string[]) : null;
  } catch {
    return null;
  }
}
export function saveKnowledge(ids: string[]) {
  localStorage.setItem(KNOWLEDGE_KEY, JSON.stringify(ids));
}
