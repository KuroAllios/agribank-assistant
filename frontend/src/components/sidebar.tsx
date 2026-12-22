"use client";

import clsx from "clsx";
import {
  FileDown,
  FolderOpen,
  MessageSquareText,
  Plus,
  Settings,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";
import { BrandMark } from "@/components/brand";
import {
  type ConversationSummary,
  deleteConversation,
  onConversationsChanged,
  requestNewChat,
} from "@/lib/chat";
import { useResource } from "@/lib/use-resource";

type ModelStatus = {
  llm_base_url: string;
  server: { server: string; reachable: boolean };
  chat_model: string;
};

const SERVER_NAMES: Record<string, string> = {
  lmstudio: "LM Studio",
  ollama: "Ollama",
  openrouter: "OpenRouter",
  openai: "Máy chủ OpenAI-compatible",
  chatgpt: "Tài khoản ChatGPT",
};

const NAV = [
  {
    href: "/",
    label: "Hỏi đáp",
    icon: MessageSquareText,
    match: (p: string) => p === "/" || p.startsWith("/chat"),
  },
  {
    href: "/collections",
    label: "Tài liệu",
    icon: FolderOpen,
    match: (p: string) =>
      p.startsWith("/collection") || p.startsWith("/document"),
  },
  {
    href: "/forms",
    label: "Biểu mẫu",
    icon: FileDown,
    match: (p: string) => p.startsWith("/forms"),
  },
  {
    href: "/settings",
    label: "Cài đặt",
    icon: Settings,
    match: (p: string) => p.startsWith("/settings"),
  },
];

function groupByDate(items: ConversationSummary[]) {
  const startOfDay = new Date();
  startOfDay.setHours(0, 0, 0, 0);
  const day = 86_400_000;
  const groups: { label: string; items: ConversationSummary[] }[] = [
    { label: "Hôm nay", items: [] },
    { label: "7 ngày trước", items: [] },
    { label: "Cũ hơn", items: [] },
  ];
  for (const c of items) {
    const t = new Date(c.updated_at).getTime();
    if (t >= startOfDay.getTime()) groups[0].items.push(c);
    else if (t >= startOfDay.getTime() - 7 * day) groups[1].items.push(c);
    else groups[2].items.push(c);
  }
  return groups.filter((g) => g.items.length);
}

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const search = useSearchParams();
  const { data: conversations, reload } =
    useResource<ConversationSummary[]>("/conversations");
  const { data: status } = useResource<ModelStatus>("/system/status", 30_000);
  useEffect(() => onConversationsChanged(reload), [reload]);

  const activeChat = pathname.startsWith("/chat") ? search.get("id") : null;

  const remove = async (c: ConversationSummary) => {
    if (!confirm(`Xóa “${c.title}”?`)) return;
    await deleteConversation(c.id);
    reload();
    if (activeChat === c.id) router.push("/");
  };

  return (
    <nav
      aria-label="Điều hướng chính"
      className="relative flex w-64 shrink-0 flex-col overflow-hidden bg-brand-950 text-white/85"
    >
      {/* Soft glow behind the brand mark */}
      <div className="pointer-events-none absolute -top-24 -left-16 h-64 w-64 rounded-full bg-brand-600/40 blur-3xl" />

      <div className="relative flex items-center gap-2.5 px-4 pt-5 pb-4">
        <BrandMark
          size={36}
          className="shrink-0 drop-shadow-[0_4px_10px_rgb(0_0_0/0.35)]"
        />
        <div className="leading-tight">
          <div className="font-display text-[15px] font-semibold tracking-tight text-white">
            Agribank Assistant
          </div>
          <div className="text-[11.5px] text-white/50">
            Bản cài tại chi nhánh
          </div>
        </div>
      </div>

      <div className="relative px-3">
        <Link
          href="/"
          onClick={() => pathname === "/" && requestNewChat()}
          className="flex items-center justify-center gap-2 rounded-xl bg-white/[0.08] px-3 py-2.5 text-sm font-medium text-white ring-1 ring-white/10 transition ring-inset hover:bg-white/[0.13]"
        >
          <Plus className="h-4 w-4" />
          Cuộc hỏi đáp mới
        </Link>
      </div>

      <ul className="relative mt-4 flex flex-col gap-0.5 px-3">
        {NAV.map((item) => (
          <NavItem key={item.href} {...item} active={item.match(pathname)} />
        ))}
      </ul>

      <div className="scroll-dark relative mt-5 min-h-0 flex-1 overflow-y-auto px-3 pb-3">
        {conversations && conversations.length === 0 && (
          <p className="px-3 text-[12.5px] text-white/40">
            Chưa có cuộc hỏi đáp nào.
          </p>
        )}
        {groupByDate(conversations ?? []).map((g) => (
          <section key={g.label} className="mb-3">
            <h2 className="px-3 pb-1 text-[11px] font-semibold tracking-wider text-white/40 uppercase">
              {g.label}
            </h2>
            <ul className="flex flex-col gap-px">
              {g.items.map((c) => (
                <li key={c.id} className="group relative">
                  <Link
                    href={`/chat/?id=${c.id}`}
                    title={c.title}
                    className={clsx(
                      "block truncate rounded-lg py-1.5 pr-8 pl-3 text-[13px] transition",
                      activeChat === c.id
                        ? "bg-white/[0.1] text-white"
                        : "text-white/65 hover:bg-white/[0.06] hover:text-white",
                    )}
                  >
                    {c.title}
                  </Link>
                  <button
                    type="button"
                    onClick={() => remove(c)}
                    aria-label={`Xóa cuộc hỏi đáp ${c.title}`}
                    className="absolute top-1/2 right-1.5 -translate-y-1/2 cursor-pointer rounded-md p-1 text-white/40 opacity-0 transition group-hover:opacity-100 hover:bg-white/10 hover:text-white focus-visible:opacity-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>

      <Link
        href="/settings"
        title="Máy chủ mô hình"
        className="relative flex items-center gap-2.5 border-t border-white/[0.08] px-5 py-3 text-[12.5px] transition hover:bg-white/[0.06]"
      >
        <span
          className={clsx(
            "h-2 w-2 shrink-0 rounded-full",
            !status
              ? "bg-white/30"
              : status.server.reachable && status.chat_model
                ? "bg-emerald-400"
                : "bg-amber-400",
          )}
        />
        <span className="min-w-0 leading-tight">
          <span className="block truncate text-white/85">
            {!status
              ? "Đang kiểm tra…"
              : !status.server.reachable
                ? "Chưa kết nối máy chủ mô hình"
                : status.chat_model || "Chưa có mô hình hỏi đáp"}
          </span>
          <span className="block truncate text-[11px] text-white/40">
            {status?.server.reachable
              ? (SERVER_NAMES[status.server.server] ?? status.server.server)
              : status?.llm_base_url}
          </span>
        </span>
      </Link>
    </nav>
  );
}

function NavItem({
  href,
  label,
  icon: Icon,
  active,
}: {
  href: string;
  label: string;
  icon: typeof Settings;
  active: boolean;
}) {
  return (
    <li>
      <Link
        href={href}
        aria-current={active ? "page" : undefined}
        className={clsx(
          "relative flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13.5px] transition",
          active
            ? "bg-white/[0.1] font-medium text-white"
            : "text-white/65 hover:bg-white/[0.06] hover:text-white",
        )}
      >
        {active && (
          <span className="absolute top-2 bottom-2 left-0 w-[3px] rounded-full bg-gold-300" />
        )}
        <Icon className="h-4 w-4" />
        {label}
      </Link>
    </li>
  );
}
