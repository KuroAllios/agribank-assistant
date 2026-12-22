import { Suspense } from "react";
import { FormsView } from "./forms-view";

export default function FormsPage() {
  return (
    <Suspense
      fallback={<div className="p-6 text-sm text-ink-3">Đang tải…</div>}
    >
      <FormsView />
    </Suspense>
  );
}
