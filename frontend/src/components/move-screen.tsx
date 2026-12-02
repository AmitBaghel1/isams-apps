"use client";

import { useEffect, useMemo, useState } from "react";

import { useDemoUser } from "@/components/demo-user";
import { SeatBar } from "@/components/seat-bar";
import { SEVERITY_STYLE, STATUS, useDebounced } from "@/components/selection-screen";
import { TimetableGrid } from "@/components/timetable-grid";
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
  type MoveCheck,
  type SeatRow,
  type StudentHit,
  type StudentTimetable,
  getSets,
  getStudentTimetable,
  searchStudents,
  submitMove,
  validateMove,
} from "@/lib/api";

export function MoveScreen() {
  const { me } = useDemoUser();
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<StudentHit[]>([]);
  const [student, setStudent] = useState<StudentHit | null>(null);
  const [timetable, setTimetable] = useState<StudentTimetable | null>(null);
  const [gradeSets, setGradeSets] = useState<SeatRow[]>([]);
  const [fromSet, setFromSet] = useState<string | null>(null);
  const [toSet, setToSet] = useState<string | null>(null);
  const [otherCourse, setOtherCourse] = useState(false);
  const [check, setCheck] = useState<MoveCheck | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [submitted, setSubmitted] = useState(false);

  const debouncedQuery = useDebounced(query, 250);
  useEffect(() => {
    if (debouncedQuery.trim().length < 2) return;
    let live = true;
    searchStudents(debouncedQuery)
      .then((found) => live && setHits(found))
      .catch(() => live && setHits([]));
    return () => {
      live = false;
    };
  }, [debouncedQuery]);

  // Live check: every source/target pair goes to the rules engine.
  useEffect(() => {
    if (!student || !fromSet || !toSet) return;
    let live = true;
    validateMove(student.id, { from_set: fromSet, to_set: toSet })
      .then((c) => live && setCheck(c))
      .catch((e: unknown) => live && setNotice({ kind: "error", text: errorText(e) }));
    return () => {
      live = false;
    };
  }, [student, fromSet, toSet]);

  const byCode = useMemo(() => new Map(gradeSets.map((s) => [s.code, s])), [gradeSets]);
  const mySets = (timetable?.sets ?? []).filter((c) => byCode.has(c));
  const source = fromSet ? byCode.get(fromSet) : undefined;
  const targets = gradeSets.filter(
    (s) =>
      source &&
      !timetable?.sets.includes(s.code) &&
      (otherCourse ? s.code !== source.code : s.course === source.course),
  );

  if (me?.role === "teacher") {
    return (
      <Alert>
        <AlertTitle>Not available for your role</AlertTitle>
        <AlertDescription>Set moves are made by coordinators and the timetabler.</AlertDescription>
      </Alert>
    );
  }

  function choose(next: { from?: string | null; to?: string | null }) {
    if (next.from !== undefined) setFromSet(next.from);
    if (next.to !== undefined || next.from !== undefined) setToSet(next.to ?? null);
    setCheck(null);
    setNotice(null);
    setSubmitted(false);
  }

  async function pickStudent(hit: StudentHit) {
    setStudent(hit);
    setHits([]);
    setQuery(hit.id);
    choose({ from: null });
    const [tt, sets] = await Promise.all([
      getStudentTimetable(hit.id),
      getSets({ grade: hit.grade }),
    ]);
    setTimetable(tt);
    setGradeSets(sets);
  }

  async function submit() {
    if (!student || !fromSet || !toSet) return;
    try {
      const result = await submitMove(student.id, { from_set: fromSet, to_set: toSet });
      setSubmitted(true);
      setNotice({ kind: "ok", text: `Submitted as request ${result.id} for the timetabler.` });
    } catch (e) {
      setNotice({ kind: "error", text: errorText(e) });
    }
  }

  const report = check?.report;

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className="flex min-w-0 flex-col gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Student</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            <Label htmlFor="move-search">Search by name or student ID</Label>
            <Input
              id="move-search"
              name="move-search"
              autoComplete="off"
              spellCheck={false}
              placeholder="e.g. S0412 or Tan…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            {hits.length > 0 && (
              <ul
                className="max-h-56 divide-y overflow-auto rounded-md border"
                aria-label="Matching students"
              >
                {hits.map((hit) => (
                  <li key={hit.id}>
                    <button
                      type="button"
                      className="flex w-full justify-between px-3 py-2 text-left text-sm hover:bg-muted focus-visible:bg-muted focus-visible:outline-none"
                      onClick={() => pickStudent(hit)}
                    >
                      <span>
                        {hit.id} · {hit.name ?? "—"}
                      </span>
                      <span className="text-muted-foreground">
                        G{hit.grade} · {hit.programme}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        {student && timetable && (
          <Card>
            <CardHeader>
              <CardTitle>Move</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <SetSelect
                  id="from-set"
                  label="From set"
                  sets={mySets.map((c) => byCode.get(c)!)}
                  value={fromSet}
                  onChange={(v) => choose({ from: v })}
                />
                <SetSelect
                  id="to-set"
                  label="To set"
                  sets={targets}
                  value={toSet}
                  onChange={(v) => choose({ to: v })}
                  disabled={!source}
                />
              </div>
              <div className="flex items-center gap-2">
                <Checkbox
                  id="other-course"
                  checked={otherCourse}
                  onCheckedChange={(checked) => {
                    setOtherCourse(checked);
                    choose({ to: null });
                  }}
                />
                <Label htmlFor="other-course">
                  Allow a different course (checked against the selection rules)
                </Label>
              </div>
              <TimetableGrid lessons={timetable.lessons} highlight={fromSet ? [fromSet] : []} />
            </CardContent>
          </Card>
        )}
      </div>

      <Card className="h-fit lg:sticky lg:top-6">
        <CardHeader>
          <CardTitle>Rules check</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4" aria-live="polite">
          {!report ? (
            <p className="text-sm text-muted-foreground">
              Choose a student, a set to leave and a set to join.
            </p>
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
              {report.suggestions.length > 0 && (
                <div className="flex flex-col gap-2">
                  <p className="text-sm font-medium">Try instead</p>
                  {report.suggestions.map((s) => (
                    <Button
                      key={s.entities[1]}
                      variant="outline"
                      className="h-auto justify-start whitespace-normal text-left"
                      onClick={() => choose({ to: s.entities[1] })}
                    >
                      {s.detail}
                    </Button>
                  ))}
                </div>
              )}
              <div className="flex flex-col gap-3">
                <p className="text-sm font-medium">Seats after the move</p>
                {check.sets.map((s) => (
                  <div key={s.code} className="flex flex-col gap-1 text-sm">
                    <span className="flex justify-between tabular-nums">
                      <span className={s.code === fromSet || s.code === toSet ? "font-medium" : ""}>
                        {s.code}
                      </span>
                      <span>
                        {s.before === s.after ? s.after : `${s.before} → ${s.after}`} / {s.capacity}
                      </span>
                    </span>
                    <SeatBar
                      size={s.after}
                      capacity={s.capacity}
                      minSize={s.min_size}
                      label={`${s.code}: ${s.after} of ${s.capacity} seats after the move`}
                    />
                  </div>
                ))}
              </div>
              <Button onClick={submit} disabled={report.status === "fail" || submitted}>
                Submit move
              </Button>
              {report.status === "warn" && (
                <p className="text-sm text-muted-foreground">
                  The timetabler gives the override reason when approving.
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

function errorText(e: unknown) {
  return e instanceof ApiError || e instanceof Error ? e.message : String(e);
}

function SetSelect({
  id,
  label,
  sets,
  value,
  onChange,
  disabled,
}: {
  id: string;
  label: string;
  sets: SeatRow[];
  value: string | null;
  onChange: (code: string | null) => void;
  disabled?: boolean;
}) {
  const text = (s: SeatRow) => `${s.code} · ${s.course_name} · ${s.size}/${s.capacity}`;
  return (
    <div className="flex flex-col gap-1">
      <Label id={id}>{label}</Label>
      <Select
        items={sets.map((s) => ({ value: s.code, label: text(s) }))}
        value={value}
        onValueChange={(v) => onChange(v ? String(v) : null)}
        disabled={disabled}
      >
        <SelectTrigger aria-labelledby={id} className="w-full">
          <SelectValue placeholder="Choose…" />
        </SelectTrigger>
        <SelectContent>
          {sets.map((s) => (
            <SelectItem key={s.code} value={s.code}>
              {text(s)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
