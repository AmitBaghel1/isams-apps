"use client";

import { useCallback, useEffect, useState } from "react";

import { useDemoUser } from "@/components/demo-user";
import { ExplainReport } from "@/components/llm-assist";
import { SEVERITY_STYLE } from "@/components/selection-screen";
import { Loading } from "@/components/load-state";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  ApiError,
  type BatchResult,
  type ChangeRow,
  type QueueItem,
  type Report,
  approveRequest,
  batchValidate,
  downloadChangesCsv,
  getChanges,
  getQueue,
  markApplied,
  overrideRequest,
  rejectRequest,
} from "@/lib/api";
import { cn } from "@/lib/utils";

const COLOUR = {
  pass: { label: "Green", dot: "bg-emerald-600" },
  warn: { label: "Amber", dot: "bg-amber-500" },
  fail: { label: "Red", dot: "bg-red-600" },
} as const;

const TYPES = [
  { value: "all", label: "All types" },
  { value: "room_change", label: "Room change" },
  { value: "lesson_move", label: "Lesson move" },
  { value: "lesson_swap", label: "Lesson swap" },
  { value: "teacher_reassign", label: "Teacher reassign" },
  { value: "set_move", label: "Set move" },
  { value: "new_student", label: "New student" },
  { value: "subject_selection", label: "Subject selection" },
];

const STATUSES = [
  { value: "submitted", label: "Waiting" },
  { value: "approved", label: "Approved" },
  { value: "applied", label: "Applied in iSAMS" },
  { value: "rejected", label: "Rejected" },
  { value: "all", label: "All statuses" },
];

const BATCHABLE = new Set([
  "room_change",
  "lesson_move",
  "lesson_swap",
  "teacher_reassign",
  "set_move",
]);

/** The approval queue. Every decision is made by the API, which re-checks the request. */
export function ApprovalQueue() {
  const { me } = useDemoUser();
  const [type, setType] = useState("all");
  const [status, setStatus] = useState("submitted");
  const [items, setItems] = useState<QueueItem[]>([]);
  const [loaded, setLoaded] = useState(false); // the first load, for the loading state
  const [open, setOpen] = useState<string | null>(null);
  const [ticked, setTicked] = useState<string[]>([]);
  const [batch, setBatch] = useState<BatchResult | null>(null);
  const [changes, setChanges] = useState<ChangeRow[]>([]);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const timetabler = me?.role === "timetabler";
  const username = me?.username;

  const refresh = useCallback(async () => {
    const [queue, list] = await Promise.all([
      getQueue({ type: type === "all" ? "" : type, status: status === "all" ? "" : status }),
      timetabler ? getChanges() : Promise.resolve([]), // the change list is timetabler-only
    ]);
    setItems(queue);
    setChanges(list);
  }, [type, status, timetabler]);

  useEffect(() => {
    if (!username) return;
    let live = true;
    Promise.all([
      getQueue({ type: type === "all" ? "" : type, status: status === "all" ? "" : status }),
      timetabler ? getChanges() : Promise.resolve([]), // the change list is timetabler-only
    ])
      .then(([queue, list]) => {
        if (!live) return;
        setItems(queue);
        setChanges(list);
        setLoaded(true);
      })
      .catch((e: unknown) => live && setNotice({ kind: "error", text: errorText(e) }));
    return () => {
      live = false;
    };
  }, [type, status, username, timetabler]);

  if (me?.role === "teacher") {
    return (
      <Alert>
        <AlertTitle>Not available for your role</AlertTitle>
        <AlertDescription>
          Requests are approved by the timetabler, and subject selections by coordinators.
        </AlertDescription>
      </Alert>
    );
  }

  async function act(run: () => Promise<unknown>, done: string) {
    try {
      await run();
      setNotice({ kind: "ok", text: done });
      setOpen(null);
      setTicked([]);
      setBatch(null);
    } catch (e) {
      setNotice({ kind: "error", text: errorText(e) });
    }
    await refresh().catch(() => undefined);
  }

  async function checkTogether() {
    try {
      setBatch(await batchValidate(ticked));
      setNotice(null);
    } catch (e) {
      setNotice({ kind: "error", text: errorText(e) });
    }
  }

  async function download() {
    const url = URL.createObjectURL(await downloadChangesCsv());
    const a = document.createElement("a");
    a.href = url;
    a.download = "changes.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  const chosen = items.find((i) => i.id === open) ?? null;
  const pending = changes.filter((c) => !c.applied_at);

  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Card className="min-w-0">
          <CardHeader>
            <CardTitle>Requests</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div className="grid gap-4 sm:grid-cols-[220px_220px_1fr] sm:items-end">
              <Picker id="q-type" label="Type" items={TYPES} value={type} onChange={setType} />
              <Picker
                id="q-status"
                label="Status"
                items={STATUSES}
                value={status}
                onChange={setStatus}
              />
              {timetabler && (
                <Button
                  variant="outline"
                  className="sm:justify-self-end"
                  disabled={ticked.length < 2}
                  onClick={checkTogether}
                >
                  Check {ticked.length || ""} together
                </Button>
              )}
            </div>
            {!loaded ? (
              <Loading what="requests" />
            ) : items.length === 0 ? (
              <p className="text-sm text-muted-foreground">No requests match.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[560px] border-collapse text-sm">
                  <caption className="sr-only">Change requests</caption>
                  <thead>
                    <tr className="border-b text-left text-muted-foreground">
                      {timetabler && (
                        <th scope="col" className="w-8 p-2">
                          <span className="sr-only">Check together</span>
                        </th>
                      )}
                      <th scope="col" className="p-2 font-medium">
                        Request
                      </th>
                      <th scope="col" className="p-2 font-medium">
                        Change
                      </th>
                      <th scope="col" className="p-2 font-medium">
                        By
                      </th>
                      <th scope="col" className="p-2 font-medium">
                        Age
                      </th>
                      <th scope="col" className="p-2 font-medium">
                        Checked
                      </th>
                      <th scope="col" className="p-2 font-medium">
                        Status
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((i) => (
                      <tr
                        key={i.id}
                        className={cn("border-b align-top", open === i.id && "bg-muted")}
                      >
                        {timetabler && (
                          <td className="p-2">
                            {i.status === "submitted" && BATCHABLE.has(i.type) && (
                              <Checkbox
                                aria-label={`Check ${i.id} together`}
                                checked={ticked.includes(i.id)}
                                onCheckedChange={(on) =>
                                  setTicked((t) =>
                                    on ? [...t, i.id] : t.filter((x) => x !== i.id),
                                  )
                                }
                              />
                            )}
                          </td>
                        )}
                        <td className="p-2">
                          <button
                            type="button"
                            className="font-mono font-medium underline-offset-2 hover:underline focus-visible:underline focus-visible:outline-none"
                            onClick={() => setOpen(i.id)}
                          >
                            {i.id}
                          </button>
                          <div className="text-xs text-muted-foreground">
                            {TYPES.find((t) => t.value === i.type)?.label}
                          </div>
                        </td>
                        <td className="p-2">{i.summary}</td>
                        <td className="p-2">{i.requested_by}</td>
                        <td className="p-2 tabular-nums">{age(i.created_at)}</td>
                        <td className="p-2 tabular-nums">
                          v{i.current?.snapshot_version ?? i.snapshot_version}
                        </td>
                        <td className="p-2">
                          <StatusCell item={i} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {batch && <BatchCard batch={batch} />}
          </CardContent>
        </Card>

        <Card className="h-fit lg:sticky lg:top-6">
          <CardHeader>
            <CardTitle>{chosen ? `Decide ${chosen.id}` : "Decision"}</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4" aria-live="polite">
            {chosen ? (
              <DecisionPanel
                key={chosen.id}
                item={chosen}
                onApprove={(seen) =>
                  act(() => approveRequest(chosen.id, seen), `${chosen.id} approved and applied.`)
                }
                onOverride={(reasons, seen) =>
                  act(
                    () => overrideRequest(chosen.id, reasons, seen),
                    `${chosen.id} approved with override.`,
                  )
                }
                onReject={(reason) =>
                  act(() => rejectRequest(chosen.id, reason), `${chosen.id} rejected.`)
                }
              />
            ) : (
              <p className="text-sm text-muted-foreground">Open a request to decide on it.</p>
            )}
            {notice && (
              <Alert variant={notice.kind === "error" ? "destructive" : "default"}>
                <AlertDescription>{notice.text}</AlertDescription>
              </Alert>
            )}
          </CardContent>
        </Card>
      </div>

      {timetabler && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between gap-4">
            <CardTitle>Change list for iSAMS</CardTitle>
            <Button variant="outline" disabled={pending.length === 0} onClick={download}>
              Download CSV
            </Button>
          </CardHeader>
          <CardContent>
            {pending.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                Nothing waiting to be entered in iSAMS.
              </p>
            ) : (
              <ol className="flex flex-col divide-y text-sm">
                {pending.map((c) => (
                  <li key={c.id} className="flex items-center justify-between gap-4 py-2">
                    <span>
                      <span className="font-mono text-xs text-muted-foreground">
                        {c.request_id}.{c.seq}
                      </span>{" "}
                      {c.description}
                    </span>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() =>
                        act(
                          () => markApplied(c.id),
                          `${c.description}: marked as entered in iSAMS.`,
                        )
                      }
                    >
                      Mark applied
                    </Button>
                  </li>
                ))}
              </ol>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function StatusCell({ item }: { item: QueueItem }) {
  if (item.status !== "submitted") {
    return <span className="capitalize">{item.status}</span>;
  }
  const was = item.report?.status;
  const now = item.current?.status ?? was;
  if (!now) return null;
  const hard = (r: Report | null) =>
    [...new Set(r?.violations.filter((v) => v.severity !== "info").map((v) => v.rule))].join(", ");
  return (
    <span className="flex flex-col gap-0.5">
      <Dot status={now} />
      {item.current && was && was !== now && (
        <span className="text-xs text-muted-foreground">
          was {COLOUR[was].label.toLowerCase()}, now {COLOUR[now].label.toLowerCase()}
          {hard(item.current) && `: ${hard(item.current)}`}
        </span>
      )}
    </span>
  );
}

function Dot({ status }: { status: Report["status"] }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden className={cn("size-2.5 rounded-full", COLOUR[status].dot)} />
      {COLOUR[status].label}
    </span>
  );
}

function Violations({ report }: { report: Report }) {
  if (report.violations.length === 0) {
    return <p className="text-sm text-muted-foreground">No issues found.</p>;
  }
  return (
    <ul className="flex flex-col gap-2 text-sm">
      {report.violations.map((v, i) => (
        <li key={`${v.rule}-${i}`} className="flex flex-col gap-1">
          <span className="flex items-center gap-2">
            <Badge variant={SEVERITY_STYLE[v.severity]}>{v.severity}</Badge>
            <span className="font-mono text-xs">{v.rule}</span>
          </span>
          <span>{v.message}</span>
        </li>
      ))}
    </ul>
  );
}

function DecisionPanel({
  item,
  onApprove,
  onOverride,
  onReject,
}: {
  item: QueueItem;
  onApprove: (seen: { seen_version: number; seen_status: Report["status"] }) => void;
  onOverride: (
    reasons: Record<string, string>,
    seen: { seen_version: number; seen_status: Report["status"] },
  ) => void;
  onReject: (reason: string) => void;
}) {
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [rejectReason, setRejectReason] = useState("");
  const report = item.current ?? item.report;
  if (!report) return null;
  const seen = { seen_version: report.snapshot_version, seen_status: report.status };
  const soft = [
    ...new Set(report.violations.filter((v) => v.severity === "soft").map((v) => v.rule)),
  ];
  const open = item.status === "submitted";

  return (
    <>
      <p className="text-sm">{item.summary}</p>
      <span className="text-sm">
        <Dot status={report.status} />
        <span className="text-muted-foreground"> · checked at v{report.snapshot_version}</span>
      </span>
      <Violations report={report} />
      <ExplainReport report={report} />
      {!open ? (
        <p className="text-sm text-muted-foreground">
          {item.status} by {item.decided_by}
          {item.decision_reason && `: ${item.decision_reason}`}
        </p>
      ) : item.type === "new_student" ? (
        <p className="text-sm text-muted-foreground">
          Approving new students isn&apos;t in the demo yet; you can reject the request.
        </p>
      ) : report.status === "fail" ? (
        <p className="text-sm text-muted-foreground">
          A red request can&apos;t be approved. Reject it, or ask for a new request.
        </p>
      ) : report.status === "pass" ? (
        <Button onClick={() => onApprove(seen)}>Approve and apply</Button>
      ) : (
        <div className="flex flex-col gap-3">
          {soft.map((rule) => (
            <div key={rule} className="flex flex-col gap-1">
              <Label htmlFor={`why-${rule}`}>Override reason for {rule}</Label>
              <Input
                id={`why-${rule}`}
                name={`why-${rule}`}
                autoComplete="off"
                value={reasons[rule] ?? ""}
                onChange={(e) => setReasons({ ...reasons, [rule]: e.target.value })}
              />
            </div>
          ))}
          <Button
            disabled={soft.some((r) => !reasons[r]?.trim())}
            onClick={() => onOverride(reasons, seen)}
          >
            Approve with override
          </Button>
        </div>
      )}
      {open && (
        <div className="flex flex-col gap-1 border-t pt-4">
          <Label htmlFor="reject-why">Reason for rejecting</Label>
          <div className="flex gap-2">
            <Input
              id="reject-why"
              name="reject-why"
              autoComplete="off"
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
            />
            <Button
              variant="destructive"
              disabled={!rejectReason.trim()}
              onClick={() => onReject(rejectReason)}
            >
              Reject
            </Button>
          </div>
        </div>
      )}
    </>
  );
}

function BatchCard({ batch }: { batch: BatchResult }) {
  return (
    <div className="flex flex-col gap-3 rounded-md border p-3" aria-live="polite">
      <p className="flex items-center gap-2 text-sm font-medium">
        Checked together at v{batch.snapshot_version}: <Dot status={batch.status} />
      </p>
      {batch.requests.map((r) => (
        <div key={r.id} className="flex flex-col gap-1 text-sm">
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-mono font-medium">{r.id}</span>
            alone <Dot status={r.alone.status} />, together <Dot status={r.together.status} />
          </span>
          {r.together.violations
            .filter((v) => v.rule === "BATCH_CONFLICT")
            .map((v) => (
              <span key={v.message} className="flex items-center gap-2">
                <Badge variant="destructive">{v.rule}</Badge>
                {v.message}
              </span>
            ))}
        </div>
      ))}
    </div>
  );
}

const unit = (u: string) => new Intl.NumberFormat("en-GB", { style: "unit", unit: u });
const [MINUTES, HOURS, DAYS] = ["minute", "hour", "day"].map(unit);

function age(iso: string) {
  const minutes = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (minutes < 60) return MINUTES.format(minutes);
  if (minutes < 60 * 24) return HOURS.format(Math.round(minutes / 60));
  return DAYS.format(Math.round(minutes / (60 * 24)));
}

function errorText(e: unknown) {
  return e instanceof ApiError || e instanceof Error ? e.message : String(e);
}

function Picker({
  id,
  label,
  items,
  value,
  onChange,
}: {
  id: string;
  label: string;
  items: { value: string; label: string }[];
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <div className="flex flex-col gap-1">
      <Label id={id}>{label}</Label>
      <Select items={items} value={value} onValueChange={(v) => v && onChange(String(v))}>
        <SelectTrigger aria-labelledby={id} className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {items.map((i) => (
            <SelectItem key={i.value} value={i.value}>
              {i.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
