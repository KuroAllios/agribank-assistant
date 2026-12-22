"use client";

import { useSearchParams } from "next/navigation";
import { ChatView } from "@/components/chat/chat-view";
import { ErrorNote } from "@/components/ui";
import { type ConversationDetail, conversationCache } from "@/lib/chat";
import { useResource } from "@/lib/use-resource";

export function ChatRoute() {
  const id = useSearchParams().get("id");
  if (!id) return <ChatView initial={null} />;
  return <ChatLoader key={id} id={id} />;
}

function ChatLoader({ id }: { id: string }) {
  // A conversation that just streamed on this tab is already in the cache: no refetch flash.
  const cached = conversationCache.get(id);
  const { data, error } = useResource<ConversationDetail>(
    cached ? null : `/conversations/${id}`,
  );
  const detail = cached ?? data;
  if (error) {
    return (
      <div className="mx-auto mt-16 w-full max-w-md px-6">
        <ErrorNote error={error} />
      </div>
    );
  }
  if (!detail) {
    return (
      <div
        className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-6 pt-20"
        aria-busy="true"
      >
        {[0.6, 0.9, 0.75].map((w, i) => (
          <div
            key={i}
            className="h-4 animate-pulse rounded-md bg-line"
            style={{ width: `${w * 100}%` }}
          />
        ))}
      </div>
    );
  }
  return <ChatView initial={detail} />;
}
