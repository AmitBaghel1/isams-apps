"use client";

import { useEffect, useMemo, useState } from "react";

import { useDemoUser } from "@/components/demo-user";
import { DescribeChange, ExplainReport } from "@/components/llm-assist";
import { SEVERITY_STYLE, STATUS, useDebounced } from "@/components/selection-screen";
import { TimetableGrid, lessonKey } from "@/components/timetable-grid";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
  type MoveReport,
  type TimetableChange,
  type TimetableLesson,
  type TimetableOptions,
  getTimetable,
  getTimetableOptions,
  roomLabel,
  submitChange,
  validateChange,
} from "@/lib/api";

type Kind = TimetableChange["type"];

const KINDS: { value: Kind; label: string }[] = [
  { value: "room_change", label: "Room change" },
  { value: "lesson_move", label: "Move the lesson" },
  { value: "lesson_swap", label: "Swap with another lesson" },
  { value: "reassign", label: "Reassign the teacher" },
];

const KEEP_ROOM = "__keep";

/** One timetable change request, checked live by the rules engine. */
export function RequestForm() {
  const { me } = useDemoUser();
  const [options, setOptions] = useState<TimetableOptions | null>(null);
  const [picked, setPicked] = useState<string | null>(null); // the timetabler's chosen teacher
  const teacher = me?.role === "teacher" ? me.teacher_code : picked;
  const [lessons, setLessons] = useState<TimetableLesson[]>([]);
  const [kind, setKind] = useState<Kind>("room_change");
  const [first, setFirst] = useState<TimetableLesson | null>(null);
  const [second, setSecond] = useState<TimetableLesson | null>(null);
  const [room, setRoom] = useState<string | null>(null);
  const [toPeriod, setToPeriod] = useState<string | null>(null);
  const [newTeacher, setNewTeacher] = useState<string | null>(null);
  const [report, setReport] = useState<MoveReport | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [submitted, setSubmitted] = useState(false);

  const username = me?.username;
  useEffect(() => {
    if (!username) return; // wait for the demo user: every call carries it
    getTimetableOptions()
      .then(setOptions)
      .catch((e: unknown) => setNotice({ kind: "error", text: errorText(e) }));
  }, [username]);

  useEffect(() => {
    if (!teacher) return;
    let live = true;
    getTimetable("teacher", teacher)
      .then((t) => live && setLessons(t.lessons))
      .catch((e: unknown) => live && setNotice({ kind: "error", text: errorText(e) }));
    return () => {
      live = false;
    };
  }, [teacher]);

  const change = useMemo(
    () => buildChange(kind, first, second, room, toPeriod, newTeacher),
    [kind, first, second, room, toPeriod, newTeacher],
  );
  // Every complete change goes to the rules engine; the screen never decides validity.
  const pending = useDebounced(change ? JSON.stringify(change) : null, 250);
  useEffect(() => {
    if (!pending) return;
    let live = true;
    validateChange(JSON.parse(pending) as TimetableChange)
      .then((r) => live && setReport(r))
      .catch((e: unknown) => live && setNotice({ kind: "error", text: errorText(e) }));
    return () => {
      live = false;
    };
  }, [pending]);

  if (me && me.role !== "teacher" && me.role !== "timetabler") {
    return (
      <Alert>
        <AlertTitle>Not available for your role</AlertTitle>
        <AlertDescription>
          Timetable change requests are made by teachers and the timetabler.
        </AlertDescription>
      </Alert>
    );
  }

  function reset(next: Partial<{ kind: Kind; first: TimetableLesson | null }> = {}) {
    if (next.kind !== undefined) setKind(next.kind);
    if (next.first !== undefined) setFirst(next.first);
    setSecond(null);
    setRoom(null);
    setToPeriod(null);
    setNewTeacher(null);
    setReport(null);
    setNotice(null);
    setSubmitted(false);
  }

  function select(l: TimetableLesson) {
    const key = lessonKey(l);
    if (first && lessonKey(first) === key) return reset({ first: null });
    if (kind === "lesson_swap" && first) {
      setSecond(second && lessonKey(second) === key ? null : l);
      setReport(null);
      setSubmitted(false);
      return;
    }
    reset({ first: l });
  }

  /** Fill the form from a parsed change (day 13). The lessons come from the API. */
  async function fill(c: TimetableChange) {
    const refs = c.type === "lesson_swap" ? [c.a, c.b] : [c];
    const found = await Promise.all(
      refs.map(async (r) => {
        const t = await getTimetable("set", r.set);
        const hit = t.lessons.find((l) => l.period_id === r.period);
        if (!hit) throw new Error(`${r.set} has no lesson at ${r.period}`);
        return hit;
      }),
    );
    if (me?.role === "timetabler") setPicked(found[0].teacher);
    reset({ kind: c.type, first: found[0] });
    if (c.type === "lesson_swap") setSecond(found[1]);
    if (c.type === "room_change") setRoom(c.room);
    if (c.type === "lesson_move") {
      setToPeriod(c.to_period);
      setRoom(c.room ?? null);
    }
    if (c.type === "reassign") setNewTeacher(c.teacher);
  }

  async function submit() {
    if (!change) return;
    try {
      const saved = await submitChange(change);
      setSubmitted(true);
      setReport(saved.report);
      setNotice({ kind: "ok", text: `Submitted as request ${saved.id} for the timetabler.` });
    } catch (e) {
      setNotice({ kind: "error", text: errorText(e) });
    }
  }

  const rooms = options?.rooms ?? [];
  const roomItems = rooms.map((r) => ({
    value: r.code,
    label: `${r.code} · ${r.type} · ${r.capacity} seats`,
  }));
  const moveRoomItems = [{ value: KEEP_ROOM, label: "Keep its room" }, ...roomItems];
  const selected = [first, second].filter((l) => l !== null).map(lessonKey);
  const target = kind === "lesson_move" ? toPeriod : null;

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className="flex min-w-0 flex-col gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Change</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <DescribeChange onChange={fill} />
            <div className="grid gap-4 sm:grid-cols-2">
              {me?.role === "timetabler" && (
                <Picker
                  id="rq-teacher"
                  label="Teacher"
                  items={(options?.teachers ?? []).map((t) => ({ value: t, label: t }))}
                  value={picked}
                  onChange={(v) => {
                    setPicked(v);
                    setLessons([]);
                    reset({ first: null });
                  }}
                />
              )}
              <Picker
                id="rq-kind"
                label="Type of change"
                items={KINDS}
                value={kind}
                onChange={(v) => v && reset({ kind: v as Kind })}
              />
            </div>
            <p className="text-sm text-muted-foreground">
              {!first
                ? "Click the lesson to change."
                : kind === "lesson_swap" && !second
                  ? `Now click the lesson to swap ${first.set} (${first.period_id}) with.`
                  : second
                    ? `Swap ${first.set} at ${first.period_id} with ${second.set} at ${second.period_id}.`
                    : `Lesson: ${first.set} at ${first.period_id} in ${roomLabel(first.room, "no room")}.`}
            </p>
            {first && kind === "room_change" && (
              <Picker
                id="rq-room"
                label="New room"
                items={roomItems}
                value={room}
                onChange={setRoom}
              />
            )}
            {first && kind === "lesson_move" && (
              <div className="grid gap-4 sm:grid-cols-2">
                <Picker
                  id="rq-period"
                  label="Move to period"
                  items={(options?.periods ?? []).map((p) => ({ value: p, label: p }))}
                  value={toPeriod}
                  onChange={setToPeriod}
                />
                <Picker
                  id="rq-move-room"
                  label="Room"
                  items={moveRoomItems}
                  value={room ?? KEEP_ROOM}
                  onChange={(v) => setRoom(v === KEEP_ROOM ? null : v)}
                />
              </div>
            )}
            {first && kind === "reassign" && (
              <Picker
                id="rq-new-teacher"
                label="New teacher"
                items={(options?.teachers ?? [])
                  .filter((t) => t !== first.teacher)
                  .map((t) => ({ value: t, label: t }))}
                value={newTeacher}
                onChange={setNewTeacher}
              />
            )}
            {teacher && (
              <TimetableGrid
                lessons={lessons}
                onSelect={select}
                selected={selected}
                target={target}
              />
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="h-fit lg:sticky lg:top-6">
        <CardHeader>
          <CardTitle>Rules check</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4" aria-live="polite">
          {!report ? (
            <p className="text-sm text-muted-foreground">Choose a lesson and what should change.</p>
          ) : (
            <>
              <Badge variant={STATUS[report.status].variant}>{STATUS[report.status].label}</Badge>
              {report.violations.length === 0 ? (
                <p className="text-sm text-muted-foreground">No issues found.</p>
              ) : (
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
              )}
              <ExplainReport report={report} />
              {report.suggestions.length > 0 && (
                <div className="flex flex-col gap-2">
                  <p className="text-sm font-medium">Try instead</p>
                  {report.suggestions.map((s) => (
                    <Button
                      key={s.detail}
                      variant="outline"
                      className="h-auto justify-start whitespace-normal text-left"
                      onClick={() => {
                        setSubmitted(false);
                        setNotice(null);
                        if (s.kind === "free_room") return setRoom(s.entities[0]);
                        setToPeriod(s.entities[0]);
                        setRoom(s.entities[2] ?? null);
                      }}
                    >
                      {s.detail}
                    </Button>
                  ))}
                </div>
              )}
              <Button onClick={submit} disabled={!change || submitted}>
                Submit request
              </Button>
              {report.status === "fail" && (
                <p className="text-sm text-muted-foreground">
                  A failing request can still be submitted; the timetabler can&apos;t approve it
                  until it passes.
                </p>
              )}
            </>
          )}
          {notice && (
            <Alert variant={notice.kind === "error" ? "destructive" : "default"}>
              <AlertDescription>{notice.text}</AlertDescription>
            </Alert>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function buildChange(
  kind: Kind,
  first: TimetableLesson | null,
  second: TimetableLesson | null,
  room: string | null,
  toPeriod: string | null,
  newTeacher: string | null,
): TimetableChange | null {
  if (!first) return null;
  const ref = { set: first.set, period: first.period_id };
  switch (kind) {
    case "room_change":
      return room ? { type: kind, ...ref, room } : null;
    case "lesson_move":
      return toPeriod
        ? { type: kind, ...ref, to_period: toPeriod, ...(room ? { room } : {}) }
        : null;
    case "lesson_swap":
      return second
        ? { type: kind, a: ref, b: { set: second.set, period: second.period_id } }
        : null;
    case "reassign":
      return newTeacher ? { type: kind, ...ref, teacher: newTeacher } : null;
  }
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
  value: string | null;
  onChange: (value: string | null) => void;
}) {
  return (
    <div className="flex flex-col gap-1">
      <Label id={id}>{label}</Label>
      <Select items={items} value={value} onValueChange={(v) => onChange(v ? String(v) : null)}>
        <SelectTrigger aria-labelledby={id} className="w-full">
          <SelectValue placeholder="Choose…" />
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
