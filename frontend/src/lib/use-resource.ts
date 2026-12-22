"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";

// Last response per path, shown at once on the next mount while it refetches: pages that
// remount (new chat -> /chat/[id]) don't flash empty pickers.
const lastData = new Map<string, unknown>();

/** GET an API path; `reload()` refetches; `pollMs` refetches on an interval while set. */
export function useResource<T>(path: string | null, pollMs?: number) {
  const [state, setState] = useState<{ data?: T; error?: string }>(() => ({
    data: path ? (lastData.get(path) as T | undefined) : undefined,
  }));
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!path) return;
    let alive = true;
    api<T>(path).then(
      (data) => {
        lastData.set(path, data);
        if (alive) setState({ data });
      },
      (e: Error) => alive && setState((s) => ({ ...s, error: e.message })),
    );
    return () => {
      alive = false;
    };
  }, [path, tick]);

  useEffect(() => {
    if (!pollMs) return;
    const t = setInterval(() => setTick((x) => x + 1), pollMs);
    return () => clearInterval(t);
  }, [pollMs]);

  const reload = useCallback(() => setTick((x) => x + 1), []);
  return { data: state.data, error: state.error, reload };
}
