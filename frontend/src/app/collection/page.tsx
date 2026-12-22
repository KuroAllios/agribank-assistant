import { Suspense } from "react";
import { CollectionView } from "./collection-view";

export default function CollectionPage() {
  return (
    <Suspense
      fallback={<div className="p-6 text-sm text-ink-3">Đang tải…</div>}
    >
      <CollectionView />
    </Suspense>
  );
}
