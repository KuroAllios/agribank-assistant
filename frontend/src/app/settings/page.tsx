import { Suspense } from "react";
import { SettingsView } from "./settings-view";

export default function SettingsPage() {
  return (
    <Suspense
      fallback={<div className="p-6 text-sm text-ink-3">Đang tải…</div>}
    >
      <SettingsView />
    </Suspense>
  );
}
