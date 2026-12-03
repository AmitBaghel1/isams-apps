"use client";

import { useState } from "react";

import { SEVERITY_STYLE, STATUS } from "@/components/selection-screen";
import { TimetableGrid } from "@/components/timetable-grid";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { PlacementSearch } from "@/lib/api";

/** Runs a placement search and lists the ranked results. The API ranks and checks them. */
export function PlacementResults({
  title,
  runLabel,
  chooseLabel,
  disabled,
  run,
  choose,
}: {
  title: string;
  runLabel: string;
  chooseLabel: string;
  disabled: boolean;
  run: () => Promise<PlacementSearch>;
  choose: (sets: string[]) => Promise<string>; // returns the confirmation to show
}) {
  const [found, setFound] = useState<PlacementSearch | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [chosen, setChosen] = useState<number | null>(null);

  async function search() {
    setBusy(true);
    setNotice(null);
    setChosen(null);
    try {
      const result = await run();
      setFound(result);
      setOpen(result.results.length ? 1 : null);
    } catch (e) {
      setNotice({ kind: "error", text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  async function pick(rank: number, sets: string[]) {
    try {
      setNotice({ kind: "ok", text: await choose(sets) });
      setChosen(rank);
    } catch (e) {
      setNotice({ kind: "error", text: e instanceof Error ? e.message : String(e) });
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4" aria-live="polite">
        <Button className="w-fit" onClick={search} disabled={disabled || busy}>
          {busy ? "Searching…" : runLabel}
        </Button>

        {found && found.no_set.length > 0 && (
          <Alert>
            <AlertTitle>No set this year</AlertTitle>
            <AlertDescription>
              {found.no_set.join(", ")} has no set in this grade, so it can&apos;t be placed.
            </AlertDescription>
          </Alert>
        )}
        {found && found.report.status === "fail" && (
          <p className="text-sm">The selection fails a hard rule; fix it before placing.</p>
        )}
        {found && found.no_set.length === 0 && found.report.status !== "fail" && (
          <p className="text-sm text-muted-foreground">
            {found.results.length === 0
              ? "No clash-free combination has a seat in every set."
              : `Top ${found.results.length} of ${found.searched} combinations, best first.`}
          </p>
        )}

        <ol className="flex flex-col gap-3">
          {found?.results.map((r) => (
            <li key={r.rank} className="flex flex-col gap-3 rounded-md border p-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium tabular-nums">#{r.rank}</span>
                <Badge variant={STATUS[r.report.status].variant}>
                  {STATUS[r.report.status].label}
                </Badge>
              </div>
              <ul
                className="flex flex-wrap gap-1.5 text-xs"
                aria-label={`Sets in option ${r.rank}`}
              >
                {r.sets
                  .filter((s) => s.joining)
                  .map((s) => (
                    <li key={s.code} className="rounded border px-1.5 py-0.5">
                      <span className="font-mono">{s.code}</span> {s.course_name}{" "}
                      <span className="text-muted-foreground tabular-nums">
                        {s.size}/{s.capacity}
                      </span>
                    </li>
                  ))}
              </ul>
              {r.report.violations.length > 0 && (
                <ul className="flex flex-col gap-1 text-sm">
                  {r.report.violations.map((v, i) => (
                    <li key={`${v.rule}-${i}`} className="flex items-start gap-2">
                      <Badge variant={SEVERITY_STYLE[v.severity]}>{v.rule}</Badge>
                      <span>{v.message}</span>
                    </li>
                  ))}
                </ul>
              )}
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  aria-expanded={open === r.rank}
                  onClick={() => setOpen(open === r.rank ? null : r.rank)}
                >
                  {open === r.rank ? "Hide timetable" : "Show timetable"}
                </Button>
                <Button
                  size="sm"
                  onClick={() =>
                    pick(
                      r.rank,
                      r.sets.map((s) => s.code),
                    )
                  }
                  disabled={chosen !== null}
                >
                  {chosen === r.rank ? "Chosen" : chooseLabel}
                </Button>
              </div>
              {open === r.rank && (
                <TimetableGrid
                  lessons={r.lessons}
                  highlight={r.sets.filter((s) => s.joining).map((s) => s.code)}
                />
              )}
            </li>
          ))}
        </ol>

        {notice && (
          <Alert variant={notice.kind === "error" ? "destructive" : "default"}>
            <AlertDescription>{notice.text}</AlertDescription>
          </Alert>
        )}
      </CardContent>
    </Card>
  );
}
