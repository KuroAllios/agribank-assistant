import { Suspense } from "react";
import { CollectionsView } from "./collections-view";

export default function CollectionsPage() {
  return (
    <Suspense
      fallback={<div className="p-6 text-sm text-ink-3">Đang tải…</div>}
    >
      <CollectionsView />
    </Suspense>
  );
}
