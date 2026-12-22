import { Suspense } from "react";
import { ChatRoute } from "./chat-route";

export default function ChatPage() {
  return (
    <Suspense fallback={<div className="flex-1" />}>
      <ChatRoute />
    </Suspense>
  );
}
