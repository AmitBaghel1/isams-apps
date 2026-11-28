"use client";

import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { getHealth, type Health } from "@/lib/api";

type State = { kind: "loading" } | { kind: "up"; health: Health } | { kind: "down" };

const POLL_MS = 10_000;
const TIMEOUT_MS = 5_000;

export function HealthBadge() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let unmounted = false;
    let controller = new AbortController();

    async function check() {
      // Supersede any check still in flight; a hung API then counts as down via the timeout.
      controller.abort();
      controller = new AbortController();
      const superseded = controller.signal;
      try {
        const health = await getHealth(
          AbortSignal.any([superseded, AbortSignal.timeout(TIMEOUT_MS)]),
        );
        if (!unmounted) setState({ kind: "up", health });
      } catch {
        if (!unmounted && !superseded.aborted) setState({ kind: "down" });
      }
    }

    check();
    const timer = setInterval(check, POLL_MS);
    return () => {
      unmounted = true;
      clearInterval(timer);
      controller.abort();
    };
  }, []);

  let label: string;
  let variant: "outline" | "secondary" | "destructive";
  if (state.kind === "loading") {
    label = "Checking API…";
    variant = "outline";
  } else if (state.kind === "down") {
    label = "API down";
    variant = "destructive";
  } else {
    const { db, snapshot_version } = state.health;
    label = `API ok · DB ${db}${snapshot_version !== null ? ` · v${snapshot_version}` : ""}`;
    variant = db === "ok" ? "secondary" : "destructive";
  }

  return (
    <span role="status" aria-live="polite">
      <Badge variant={variant}>{label}</Badge>
    </span>
  );
}
