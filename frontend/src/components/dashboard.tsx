"use client";

import { useEffect, useState } from "react";

import { useDemoUser } from "@/components/demo-user";
import { LoadError, Loading } from "@/components/load-state";
import { useScenario } from "@/components/scenario";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  type QueueItem,
  type RequestStatus,
  type SeatRow,
  getHealth,
  getQueue,
  getSets,
  resetDemo,
  runScenario,
} from "@/lib/api";

const STATUSES: RequestStatus[] = ["submitted", "approved", "rejected", "applied"];

// Button labels only; the API returns each scenario's full title, user, screen and steps.
const SCENARIOS = [
  "Room already booked",
  "Move onto students’ lessons",
  "Teacher swaps two lessons",
  "Pathway A: Art and Music",
  "IB with no Group 2",
  "SC student, Spanish only",
  "Korean IB placement",
  "Student into a full set",
  "Two requests, one room",
];

type Summary = { version: number | null; queue: QueueItem[]; sets: SeatRow[] };

/** Open requests, recent approvals, seats and the snapshot, plus the timetabler's demo controls. */
export function Dashboard() {
  const { me } = useDemoUser();
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [reloads, setReloads] = useState(0);

  useEffect(() => {
    if (!me) return; // every call names the demo user
    let live = true;
    Promise.all([getHealth(), getQueue({}), getSets({})])
      .then(([health, queue, sets]) => {
        if (live) setSummary({ version: health.snapshot_version, queue, sets });
      })
      .catch((e) => live && setError(e));
    return () => {
      live = false;
    };
  }, [me, reloads]);

  return (
    <div className="flex flex-col gap-6">
      {me?.role === "timetabler" && (
        <DemoControls
          onReset={() => {
            setError(null);
            setReloads((n) => n + 1);
          }}
        />
      )}
      {error ? (
        <LoadError what="the dashboard" error={error} />
      ) : !summary ? (
        <Loading what="the dashboard" />
      ) : (
        <Overview summary={summary} />
      )}
    </div>
  );
}

function Overview({ summary }: { summary: Summary }) {
  const { version, queue, sets } = summary;
  const count = (s: RequestStatus) => queue.filter((q) => q.status === s).length;
  const recent = queue
    .filter((q) => q.status === "approved" || q.status === "applied")
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
    .slice(0, 5);
  const full = sets.filter((s) => s.size >= s.capacity).length;
  const below = sets.filter((s) => s.below_min).length;
  const seats = sets.reduce((n, s) => n + Math.max(s.capacity - s.size, 0), 0);

  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Stat title="Snapshot version" value={version ?? "—"} note="Goes up with each approval" />
        <Stat
          title="Open requests"
          value={count("submitted")}
          note={STATUSES.slice(1)
            .map((s) => `${count(s)} ${s}`)
            .join(" · ")}
        />
        <Stat
          title="Seats"
          value={`${full} full`}
          note={`${sets.length} sets · ${below} below minimum · ${seats} free seats`}
        />
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Recent approvals</CardTitle>
        </CardHeader>
        <CardContent>
          {recent.length === 0 ? (
            <p className="text-sm text-muted-foreground">No approvals yet.</p>
          ) : (
            <ul className="divide-y text-sm">
              {recent.map((q) => (
                <li key={q.id} className="flex flex-wrap items-center gap-2 py-2">
                  <span className="font-mono text-xs">{q.id}</span>
                  <span className="min-w-0 flex-1 break-words">{q.summary}</span>
                  <Badge variant="secondary">{q.status}</Badge>
                  {q.decided_by && <span className="text-muted-foreground">by {q.decided_by}</span>}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </>
  );
}

function Stat({ title, value, note }: { title: string; value: string | number; note: string }) {
  return (
    <Card>
      <CardHeader>
        <CardDescription>{title}</CardDescription>
        <CardTitle className="text-3xl tabular-nums">{value}</CardTitle>
      </CardHeader>
      <CardContent className="text-sm text-muted-foreground">{note}</CardContent>
    </Card>
  );
}

function DemoControls({ onReset }: { onReset: () => void }) {
  const { start } = useScenario();
  const [busy, setBusy] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const scenario = async (n: number) => {
    setBusy(`scenario ${n}`);
    setMessage(null);
    try {
      await start(await runScenario(n));
    } catch (e) {
      setMessage(`Scenario ${n} didn’t start: ${e instanceof Error ? e.message : e}`);
    } finally {
      setBusy(null); // Next keeps this page's state when it navigates away and back
    }
  };

  const reset = async () => {
    setConfirming(false);
    setBusy("reset");
    setMessage(null);
    try {
      const done = await resetDemo();
      setMessage(`Reset done: the ${done.school} school, snapshot ${done.snapshot_version}.`);
      onReset();
    } catch (e) {
      setMessage(`Reset failed: ${e instanceof Error ? e.message : e}`);
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Demo scenarios</CardTitle>
        <CardDescription>
          Each button sets up its scenario, switches to the right demo user and opens the screen.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {SCENARIOS.map((label, i) => (
            <Button
              key={label}
              variant="outline"
              className="justify-start"
              disabled={busy !== null}
              onClick={() => scenario(i + 1)}
            >
              <span className="tabular-nums">{i + 1}.</span> {label}
            </Button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {confirming ? (
            <>
              <span className="text-sm">
                Clear every request and reload the school at snapshot 1?
              </span>
              <Button variant="destructive" onClick={reset}>
                Yes, reset
              </Button>
              <Button variant="ghost" onClick={() => setConfirming(false)}>
                Cancel
              </Button>
            </>
          ) : (
            <Button
              variant="destructive"
              disabled={busy !== null}
              onClick={() => setConfirming(true)}
            >
              {busy === "reset" ? "Resetting…" : "Reset demo"}
            </Button>
          )}
        </div>
        <p className="text-sm" aria-live="polite">
          {message}
        </p>
      </CardContent>
    </Card>
  );
}
