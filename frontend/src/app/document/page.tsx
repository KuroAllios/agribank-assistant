import { Suspense } from "react";
import { ReviewEditor } from "./review-editor";

export default function DocumentPage() {
  return (
    <Suspense
      fallback={<div className="p-6 text-sm text-ink-3">Đang tải…</div>}
    >
      <ReviewEditor />
    </Suspense>
  );
}
