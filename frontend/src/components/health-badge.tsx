"use client";

import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { getHealth, type Health } from "@/lib/api";

type State = { kind: "loading" } | { kind: "up"; health: Health } | { kind: "down" };

const POLL_MS = 10_000;

export function HealthBadge() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let controller = new AbortController();

    async function check() {
      controller.abort();
      controller = new AbortController();
      const { signal } = controller;
      try {
        const health = await getHealth(signal);
        setState({ kind: "up", health });
      } catch {
        if (!signal.aborted) setState({ kind: "down" });
      }
    }

    check();
    const timer = setInterval(check, POLL_MS);
    return () => {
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
