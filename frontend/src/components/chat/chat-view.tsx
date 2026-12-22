"use client";

import { BookOpenCheck, Code2, ListChecks, ServerCog } from "lucide-react";
import { useRouter } from "next/navigation";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import type { Collection } from "@/lib/api";
import {
  type ChatMessage,
  type ConversationDetail,
  conversationCache,
  loadKnowledge,
  type Models,
  notifyConversationsChanged,
  onNewChat,
  saveKnowledge,
  streamChat,
} from "@/lib/chat";
import { useResource } from "@/lib/use-resource";
import { Composer } from "./composer";
import { AssistantMessage, UserMessage } from "./message";
import { SourcePanel } from "./source-panel";

const SUGGESTIONS = [
  {
    icon: ListChecks,
    title: "Hướng dẫn thao tác",
    prompt:
      "Hướng dẫn từng bước cách đăng nhập và đổi mật khẩu ứng dụng Quản lý tiến độ công việc",
  },
  {
    icon: BookOpenCheck,
    title: "Tra cứu quy trình",
    prompt:
      "Quy trình xử lý văn bản đi gồm những bước nào, ai thực hiện từng bước?",
  },
  {
    icon: ServerCog,
    title: "Xử lý sự cố",
    prompt:
      "Ký số văn bản bị lỗi không nhận thiết bị token, cần kiểm tra những gì?",
  },
  {
    icon: Code2,
    title: "Viết hoặc giải thích mã",
    prompt:
      "Viết script bash kiểm tra dung lượng ổ đĩa và gửi cảnh báo khi vượt 85%",
  },
];

const tempId = () => `tmp-${Math.random().toString(36).slice(2)}`;

export function ChatView({ initial }: { initial: ConversationDetail | null }) {
  const router = useRouter();
  const { data: collections } = useResource<Collection[]>("/collections");
  const { data: models } = useResource<Models>("/models");

  const [messages, setMessages] = useState<ChatMessage[]>(
    initial?.messages ?? [],
  );
  const [conversationId, setConversationId] = useState<string | null>(
    initial?.id ?? null,
  );
  const [title, setTitle] = useState(initial?.title ?? "");
  const [draft, setDraft] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [picked, setPicked] = useState<string[] | null>(() =>
    initial
      ? initial.collection_ids
      : typeof window === "undefined"
        ? null
        : loadKnowledge(),
  );
  const [model, setModel] = useState<string | null>(initial?.model ?? null);
  const [panel, setPanel] = useState<{ messageId: string; n: number } | null>(
    null,
  );

  const abortRef = useRef<AbortController | null>(null);
  // Bumped when this view is reset or unmounted: a stream started before must not touch state
  // or navigate afterwards.
  const genRef = useRef(0);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickRef = useRef(true);

  // Default knowledge: everything readable, until the user picks.
  const readable = collections?.map((c) => c.id) ?? [];
  const selected = picked
    ? picked.filter((id) => readable.includes(id))
    : readable;
  // A conversation's model may no longer be allowed (access changed): fall back to the default.
  const allowed = models?.models ?? [];
  const activeModel =
    model && (!models || allowed.includes(model))
      ? model
      : (models?.default ?? "");

  const setSelected = (ids: string[]) => {
    setPicked(ids);
    saveKnowledge(ids);
  };

  // Keep the hand-off cache in step so /chat/[id] shows this state when navigated back to.
  useEffect(() => {
    if (conversationId && !streaming) {
      conversationCache.set(conversationId, {
        id: conversationId,
        title,
        collection_ids: selected,
        model,
        created_at: initial?.created_at ?? new Date().toISOString(),
        updated_at: new Date().toISOString(),
        messages: messages.map((m) => (m.fresh ? { ...m, fresh: false } : m)),
      });
    }
  });

  // Follow the stream unless the user scrolled up to read. Before paint, so a conversation
  // opens at the bottom without a visible jump.
  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (el && stickRef.current) el.scrollTop = el.scrollHeight;
  }, [messages]);

  useEffect(
    () => () => {
      genRef.current++;
      abortRef.current?.abort();
    },
    [],
  );

  // "New chat" clicked while this view is still on "/" (first answer streaming).
  useEffect(
    () =>
      onNewChat(() => {
        genRef.current++;
        abortRef.current?.abort();
        abortRef.current = null;
        setMessages([]);
        setConversationId(null);
        setTitle("");
        setPanel(null);
        setDraft("");
        setStreaming(false);
      }),
    [],
  );

  const patchLast = useCallback((fn: (m: ChatMessage) => ChatMessage) => {
    setMessages((ms) =>
      ms.length ? [...ms.slice(0, -1), fn(ms[ms.length - 1])] : ms,
    );
  }, []);

  const onCite = useCallback(
    (messageId: string, n: number) =>
      setPanel((p) =>
        p?.messageId === messageId && p.n === n ? null : { messageId, n },
      ),
    [],
  );

  const send = async (text: string) => {
    const wasNew = !conversationId;
    const now = new Date().toISOString();
    stickRef.current = true;
    setDraft("");
    setPanel(null);
    const userId = tempId();
    const answerId = tempId();
    setMessages((ms) => [
      ...ms,
      {
        id: userId,
        key: userId,
        fresh: true,
        role: "user",
        content: text,
        sources: [],
        created_at: now,
      },
      {
        id: answerId,
        key: answerId,
        fresh: true,
        role: "assistant",
        content: "",
        sources: [],
        created_at: now,
        streaming: true,
      },
    ]);
    setStreaming(true);
    const abort = new AbortController();
    abortRef.current = abort;
    let newId = conversationId;
    const gen = genRef.current;
    const live = () => gen === genRef.current;
    // Every update from this stream goes through here: ignored once the view moved on.
    const patch = (fn: (m: ChatMessage) => ChatMessage) =>
      live() && patchLast(fn);

    try {
      await streamChat(
        {
          message: text,
          conversation_id: conversationId ?? undefined,
          collection_ids: selected,
          model: activeModel || undefined,
        },
        {
          onMeta: (m) => {
            if (!live()) return;
            newId = m.conversation_id;
            setConversationId(m.conversation_id);
            setTitle(m.title);
            patch((msg) => ({ ...msg, sources: m.sources }));
            if (wasNew) notifyConversationsChanged();
          },
          onDelta: (t) =>
            patch((msg) => ({ ...msg, content: msg.content + t })),
          onError: (detail) => patch((msg) => ({ ...msg, error: detail })),
          onForms: (forms) => patch((msg) => ({ ...msg, forms })),
          onDone: (m) => patch((msg) => ({ ...msg, id: m.message_id })),
        },
        abort.signal,
      );
    } catch (e) {
      const stopped = (e as Error).name === "AbortError";
      patch((msg) => ({
        ...msg,
        error: stopped
          ? msg.content
            ? undefined
            : "Đã dừng."
          : (e as Error).message,
      }));
    } finally {
      notifyConversationsChanged();
      // Reset or left mid-stream: the next view owns the screen, don't touch it or navigate.
      if (live()) {
        patchLast((msg) => ({ ...msg, streaming: false }));
        setStreaming(false);
        abortRef.current = null;
        if (wasNew && newId) {
          // Move to the conversation's own URL; the cache effect hands the messages over.
          const id = newId;
          setTimeout(
            () =>
              live() && router.replace(`/chat/?id=${id}`, { scroll: false }),
            0,
          );
        }
      }
    }
  };

  const panelMessage = panel
    ? messages.find((m) => m.id === panel.messageId)
    : null;
  const empty = messages.length === 0;

  return (
    <div className="relative flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        {!empty && (
          <header className="flex h-12 shrink-0 items-center border-b border-line/70 bg-canvas/80 px-6 backdrop-blur">
            <h1 className="truncate text-[14px] font-medium text-ink">
              {title || "Cuộc hỏi đáp mới"}
            </h1>
          </header>
        )}

        <div
          ref={scrollRef}
          onScroll={(e) => {
            const el = e.currentTarget;
            stickRef.current =
              el.scrollHeight - el.scrollTop - el.clientHeight < 80;
          }}
          className="min-h-0 flex-1 overflow-y-auto"
        >
          {empty ? (
            <Welcome
              onPick={(p) => {
                setDraft(p);
                document.getElementById("chat-input")?.focus();
              }}
            />
          ) : (
            <div className="mx-auto flex max-w-3xl flex-col gap-7 px-6 pt-8 pb-10">
              {messages.map((m) =>
                m.role === "user" ? (
                  <UserMessage key={m.key ?? m.id} message={m} />
                ) : (
                  <AssistantMessage
                    key={m.key ?? m.id}
                    message={m}
                    activeCite={panel?.messageId === m.id ? panel.n : null}
                    onCite={onCite}
                  />
                ),
              )}
            </div>
          )}
        </div>

        <div className="shrink-0 bg-gradient-to-t from-canvas via-canvas to-canvas/0 px-6 pt-2 pb-5">
          <div className="mx-auto max-w-3xl">
            <Composer
              draft={draft}
              onDraftChange={setDraft}
              onSend={send}
              onStop={() => abortRef.current?.abort()}
              streaming={streaming}
              collections={collections ?? []}
              selected={selected}
              onSelectedChange={setSelected}
              models={models?.models ?? []}
              descriptions={models?.descriptions ?? {}}
              model={activeModel}
              onModelChange={setModel}
              autoFocus
            />
            {models?.external ? (
              <p className="mt-2 text-center text-[11.5px] text-amber-700">
                Đang dùng mô hình bên ngoài: không hỏi về tài liệu mật hoặc dữ
                liệu khách hàng.
              </p>
            ) : (
              <p className="mt-2 text-center text-[11.5px] text-ink-3">
                Câu trả lời có thể sai. Kiểm tra nguồn trích dẫn trước khi áp
                dụng.
              </p>
            )}
          </div>
        </div>
      </div>

      {panel && panelMessage && panelMessage.sources.length > 0 && (
        <SourcePanel
          sources={panelMessage.sources}
          n={panel.n}
          onSelect={(n) => setPanel({ messageId: panel.messageId, n })}
          onClose={() => setPanel(null)}
        />
      )}
    </div>
  );
}

function Welcome({ onPick }: { onPick: (prompt: string) => void }) {
  return (
    <div className="relative mx-auto flex min-h-full max-w-3xl flex-col justify-center px-6 py-12">
      <div
        aria-hidden
        className="pointer-events-none absolute top-1/4 left-1/2 h-72 w-[36rem] -translate-x-1/2 rounded-full bg-gradient-to-r from-brand-200/50 via-gold-100/70 to-brand-100/50 blur-3xl"
      />
      <div className="relative animate-fade-up">
        <p className="text-[13px] font-semibold tracking-wider text-brand-600 uppercase">
          Agribank Assistant
        </p>
        <h1 className="mt-2 font-display text-[34px] leading-tight font-semibold tracking-tight text-ink">
          Bạn cần hỏi gì?
        </h1>
        <p className="mt-2 max-w-xl text-[15px] leading-relaxed text-ink-2">
          Hỏi về quy trình, tài liệu hướng dẫn và hệ thống nội bộ. Câu trả lời
          ghi rõ mục tài liệu được trích dẫn.
        </p>
      </div>
      <div className="relative mt-8 grid animate-fade-up gap-3 [animation-delay:80ms] sm:grid-cols-2">
        {SUGGESTIONS.map(({ icon: Icon, title, prompt }) => (
          <button
            key={title}
            type="button"
            onClick={() => onPick(prompt)}
            className="group flex cursor-pointer flex-col items-start gap-2 rounded-2xl border border-line bg-surface/80 p-4 text-left shadow-soft backdrop-blur transition hover:-translate-y-0.5 hover:border-brand-200 hover:shadow-lift"
          >
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-50 text-brand-600 transition group-hover:bg-brand-600 group-hover:text-white">
              <Icon className="h-4 w-4" />
            </span>
            <span className="text-[13.5px] font-semibold text-ink">
              {title}
            </span>
            <span className="line-clamp-2 text-[13px] leading-snug text-ink-3">
              {prompt}
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}
