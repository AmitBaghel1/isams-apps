"use client";

import { useEffect, useMemo, useState } from "react";

import Link from "next/link";

import { useDemoUser } from "@/components/demo-user";
import { PlacementResults } from "@/components/placement-results";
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
  type Choices,
  type CourseOption,
  type IbCourseOption,
  type Profile,
  type Report,
  type SelectionOptions,
  type SelectionRequest,
  type StudentHit,
  type StudentRecord,
  approveSelection,
  getPrefill,
  getSelectionOptions,
  savePlacement,
  saveSelection,
  searchPlacement,
  searchStudents,
  validateSelection,
} from "@/lib/api";

// Which programmes a grade can choose from: a convenience for the picker only. The API
// decides whether a choice is valid.
const PROGRAMMES: Record<number, { code: string; label: string }[]> = {
  7: [{ code: "G78", label: "Grades 7–8" }],
  8: [{ code: "G78", label: "Grades 7–8" }],
  9: [
    { code: "IGCSE_A", label: "IGCSE Pathway A" },
    { code: "IGCSE_B", label: "IGCSE Pathway B" },
  ],
  10: [
    { code: "IGCSE_A", label: "IGCSE Pathway A" },
    { code: "IGCSE_B", label: "IGCSE Pathway B" },
    { code: "FC", label: "Foundation Course" },
  ],
  11: [{ code: "IBDP", label: "IB Diploma" }],
  12: [{ code: "IBDP", label: "IB Diploma" }],
};

export const SEVERITY_STYLE = {
  hard: "destructive",
  soft: "outline",
  info: "secondary",
} as const;

export const STATUS = {
  pass: { label: "Passes every rule", variant: "secondary" },
  warn: { label: "Needs an override reason", variant: "outline" },
  fail: { label: "Fails a hard rule", variant: "destructive" },
} as const;

export function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return debounced;
}

/** Put a flat IB subject list into the six group rows, each in the first group it fits. */
function toGroupRows(codes: string[], options: SelectionOptions): (string | null)[] {
  const rows: (string | null)[] = options.slots.map(() => null);
  for (const code of codes) {
    const i = options.slots.findIndex(
      (slot, n) =>
        rows[n] === null &&
        (slot.courses as IbCourseOption[]).some((c) => c.levels.some((l) => l.code === code)),
    );
    if (i >= 0) rows[i] = code;
  }
  return rows;
}

/** Subject selection; with `placement`, the same form finds sets for a new student. */
export function SelectionScreen({
  placement = false,
  initialGrade = 9,
}: {
  placement?: boolean;
  initialGrade?: number;
}) {
  const { me } = useDemoUser();
  const [mode, setMode] = useState<"existing" | "new">(placement ? "new" : "existing");
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<StudentHit[]>([]);
  const [record, setRecord] = useState<StudentRecord | null>(null);
  const [profile, setProfile] = useState<Profile>({
    grade: initialGrade,
    residency: "SC",
    mtl_status: "MTL",
    home_language: "Chinese",
  });
  const [programme, setProgramme] = useState<string | null>(
    placement ? PROGRAMMES[initialGrade][0].code : null,
  );
  const [options, setOptions] = useState<SelectionOptions | null>(null);
  const [choices, setChoices] = useState<Choices>({});
  // null until edited: the six IB group rows are then derived from the pre-filled subjects.
  const [editedRows, setIbRows] = useState<(string | null)[] | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [saved, setSaved] = useState<{ id: string; status: string } | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  const grade = mode === "existing" ? record?.grade : profile.grade;
  // A new student's grade: the user's own grades (the timetabler has every grade).
  const grades = me?.grades.length ? me.grades : [7, 8, 9, 10, 11, 12];
  const debouncedQuery = useDebounced(query, 250);

  // Search students as the user types.
  useEffect(() => {
    if (mode !== "existing" || debouncedQuery.trim().length < 2) return;
    let live = true;
    searchStudents(debouncedQuery)
      .then((found) => live && setHits(found))
      .catch(() => live && setHits([]));
    return () => {
      live = false;
    };
  }, [debouncedQuery, mode]);

  // The form for the chosen programme.
  useEffect(() => {
    if (!programme) return;
    let live = true;
    getSelectionOptions(programme)
      .then((o) => live && setOptions(o))
      .catch(
        (e: unknown) =>
          live && setNotice({ kind: "error", text: e instanceof Error ? e.message : String(e) }),
      );
    return () => {
      live = false;
    };
  }, [programme]);

  // IB: keep the six group rows and the flat subject list in step.
  const ibRows = useMemo(
    () =>
      editedRows ??
      (options?.ib && Array.isArray(choices.Subjects)
        ? toGroupRows(choices.Subjects as string[], options)
        : []),
    [editedRows, options, choices],
  );
  const ibSubjects = useMemo(() => ibRows.filter((c): c is string => !!c), [ibRows]);

  const request: SelectionRequest | null = useMemo(() => {
    if (!programme || !options || options.programme !== programme) return null;
    const body = options.ib ? { Subjects: ibSubjects } : choices;
    if (mode === "existing") {
      return record ? { student_id: record.id, programme, choices: body } : null;
    }
    return { student: profile, programme, choices: body };
  }, [programme, options, choices, ibSubjects, mode, record, profile]);

  // Live check: every change goes to the rules engine, after a short pause.
  const debouncedRequest = useDebounced(request, 300);
  useEffect(() => {
    if (!debouncedRequest) return;
    let live = true;
    validateSelection(debouncedRequest)
      .then((r) => live && setReport(r))
      .catch(
        (e: unknown) =>
          live && setNotice({ kind: "error", text: e instanceof Error ? e.message : String(e) }),
      );
    return () => {
      live = false;
    };
  }, [debouncedRequest]);

  if (me?.role === "teacher") {
    return (
      <Alert>
        <AlertTitle>Not available for your role</AlertTitle>
        <AlertDescription>
          Subject selections are checked by coordinators and the timetabler.
        </AlertDescription>
      </Alert>
    );
  }

  function resetForm() {
    setChoices({});
    setIbRows(null);
    setReport(null);
    setSaved(null);
    setReasons({});
    setNotice(null);
  }

  // A saved request holds the choices as they were saved; editing starts a new one.
  function edited() {
    setSaved(null);
    setNotice(null);
  }

  async function pickStudent(hit: StudentHit) {
    resetForm();
    const prefill = await getPrefill(hit.id);
    setRecord(prefill.record);
    setChoices(prefill.choices);
    setOptions(null);
    setProgramme(prefill.programme);
    setHits([]);
    setQuery(hit.id);
  }

  function changeProgramme(code: string) {
    resetForm();
    setOptions(null);
    setProgramme(code);
  }

  async function save() {
    if (!request) return;
    try {
      const result = await saveSelection(request);
      setSaved({ id: result.id, status: "submitted" });
      setReport(result.report);
      setNotice({ kind: "ok", text: `Saved as request ${result.id}.` });
    } catch (e) {
      setNotice({ kind: "error", text: e instanceof ApiError ? e.message : String(e) });
    }
  }

  async function approve() {
    if (!saved) return;
    try {
      const result = await approveSelection(saved.id, reasons);
      setSaved({ id: saved.id, status: result.status });
      setReport(result.report);
      setNotice({ kind: "ok", text: `Request ${saved.id} approved and recorded.` });
    } catch (e) {
      if (e instanceof ApiError && e.body?.report) setReport(e.body.report);
      setNotice({ kind: "error", text: e instanceof Error ? e.message : String(e) });
    }
  }

  const canApprove =
    grade !== undefined &&
    ((me?.role === "timetabler" && grade <= 8) ||
      (me?.role?.endsWith("_coordinator") && me.grades.includes(grade)));
  // Inline, under a slot: only rules about particular subjects. Rules that name every chosen
  // subject (the lesson total, six subjects, the HL/SL split) stay in the report panel.
  const chosen = options?.ib
    ? ibSubjects
    : Object.values(choices).flatMap((v) =>
        typeof v === "string" ? [v] : Array.isArray(v) ? v : [],
      );
  const inlineReport = report && {
    ...report,
    violations: report.violations.filter((v) => !chosen.every((c) => v.entities.includes(c))),
  };
  const softRules = [
    ...new Set(report?.violations.filter((v) => v.severity === "soft").map((v) => v.rule)),
  ];

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className="flex min-w-0 flex-col gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Student</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div
              className={placement ? "hidden" : "flex gap-2"}
              role="group"
              aria-label="Who to check"
            >
              <Button
                variant={mode === "existing" ? "default" : "outline"}
                onClick={() => {
                  setMode("existing");
                  resetForm();
                  setProgramme(null);
                }}
              >
                Existing student
              </Button>
              <Button
                variant={mode === "new" ? "default" : "outline"}
                onClick={() => {
                  setMode("new");
                  setRecord(null);
                  resetForm();
                  const g = grades.includes(profile.grade) ? profile.grade : grades[0];
                  setProfile({ ...profile, grade: g });
                  setProgramme(PROGRAMMES[g][0].code);
                }}
              >
                New student
              </Button>
            </div>

            {mode === "existing" ? (
              <div className="flex flex-col gap-2">
                <Label htmlFor="student-search">Search by name or student ID</Label>
                <Input
                  id="student-search"
                  name="student-search"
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
                {record && (
                  <p className="text-sm text-muted-foreground">
                    {record.id} · {record.name ?? "—"} · Grade {record.grade} · {record.residency} ·{" "}
                    {record.mtl_status} · home language {record.home_language ?? "—"} · form{" "}
                    {record.tutor_group}
                    {record.band ? ` · band ${record.band}` : ""}
                  </p>
                )}
              </div>
            ) : (
              <NewStudentForm
                profile={profile}
                grades={grades}
                onChange={(p) => {
                  setProfile(p);
                  if (p.grade !== profile.grade) changeProgramme(PROGRAMMES[p.grade][0].code);
                }}
              />
            )}

            {grade !== undefined && programme && (
              <div className="flex flex-col gap-2">
                <Label id="programme-label">Programme</Label>
                <Select
                  items={PROGRAMMES[grade].map((p) => ({ value: p.code, label: p.label }))}
                  value={programme}
                  onValueChange={(v) => v && changeProgramme(String(v))}
                >
                  <SelectTrigger aria-labelledby="programme-label" className="w-64">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {PROGRAMMES[grade].map((p) => (
                      <SelectItem key={p.code} value={p.code}>
                        {p.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            )}
          </CardContent>
        </Card>

        {options && options.programme === programme && (
          <Card>
            <CardHeader>
              <CardTitle>{options.name}: choices</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-5">
              <p className="text-sm text-muted-foreground">
                Fixed: {options.fixed.map((f) => `${f.name} (${f.lessons})`).join(", ")}
              </p>
              {options.ib
                ? options.slots.map((slot, i) => (
                    <IbRow
                      key={slot.name}
                      title={`${slot.name}: ${slot.title}`}
                      courses={slot.courses as IbCourseOption[]}
                      value={ibRows[i] ?? null}
                      report={inlineReport}
                      onChange={(code) => {
                        edited();
                        const next = options.slots.map((_, n) => ibRows[n] ?? null);
                        next[i] = code;
                        setIbRows(next);
                      }}
                    />
                  ))
                : options.slots.map((slot) => (
                    <SlotRow
                      key={slot.name}
                      name={slot.name}
                      picks={slot.picks}
                      courses={slot.courses as CourseOption[]}
                      value={choices[slot.name]}
                      report={inlineReport}
                      onChange={(value) => {
                        edited();
                        setChoices((c) => ({ ...c, [slot.name]: value }));
                      }}
                    />
                  ))}
              {options.eal && (
                <div className="flex items-center gap-2">
                  <Checkbox
                    id="eal"
                    checked={choices.EAL === true}
                    onCheckedChange={(checked) => {
                      edited();
                      setChoices((c) => ({ ...c, EAL: checked }));
                    }}
                  />
                  <Label htmlFor="eal">EAL (in place of the subjects it replaces)</Label>
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {placement && (
          <PlacementResults
            key={JSON.stringify(request)}
            title="Placements"
            runLabel="Find placements"
            chooseLabel="Choose this placement"
            disabled={!request || !report || report.status === "fail"}
            run={() => searchPlacement(request!)}
            choose={async (sets) => {
              const saved = await savePlacement(request!, sets);
              return `Saved as new-student request ${saved.id} for the timetabler to approve.`;
            }}
          />
        )}

        {!placement && record && saved?.status === "approved" && (
          <Alert>
            <AlertTitle>Getting {record.id} into sets</AlertTitle>
            <AlertDescription>
              <Link className="underline" href={`/placement?student=${record.id}`}>
                Find sets for these choices
              </Link>{" "}
              to create set moves for the timetabler.
            </AlertDescription>
          </Alert>
        )}
      </div>

      <ReportPanel
        report={report}
        cycle={options?.cycle_lessons ?? 50}
        saved={saved}
        canSave={!placement && mode === "existing" && !!request && !saved}
        canApprove={!placement && !!canApprove && saved?.status === "submitted"}
        softRules={softRules}
        reasons={reasons}
        onReason={(rule, text) => setReasons((r) => ({ ...r, [rule]: text }))}
        onSave={save}
        onApprove={approve}
        notice={notice}
        isNew={!placement && mode === "new"}
      />
    </div>
  );
}

function violationsFor(report: Report | null, codes: string[]) {
  return (report?.violations ?? []).filter((v) => v.entities.some((e) => codes.includes(e)));
}

function CourseSelect({
  label,
  courses,
  value,
  onChange,
}: {
  label: string;
  courses: { code: string; label: string; runs: boolean }[];
  value: string | null;
  onChange: (code: string | null) => void;
}) {
  const id = `slot-${label.replace(/\W+/g, "-")}`;
  return (
    <div className="flex flex-col gap-1">
      <Label id={id}>{label}</Label>
      <Select
        items={courses.map((c) => ({ value: c.code, label: c.label }))}
        value={value}
        onValueChange={(v) => onChange(v ? String(v) : null)}
      >
        <SelectTrigger aria-labelledby={id} className="w-full max-w-md">
          <SelectValue placeholder="Choose…" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={null}>None</SelectItem>
          {courses.map((c) => (
            <SelectItem key={c.code} value={c.code} disabled={!c.runs}>
              {c.label}
              {!c.runs && " — no set this year"}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

function SlotRow({
  name,
  picks,
  courses,
  value,
  report,
  onChange,
}: {
  name: string;
  picks: number;
  courses: CourseOption[];
  value: Choices[string];
  report: Report | null;
  onChange: (value: string | string[] | null) => void;
}) {
  const items = courses.map((c) => ({
    code: c.code,
    runs: c.runs,
    label: `${c.name} (${c.lessons} lessons)${c.home_language ? " · fee applies" : ""}`,
  }));
  const picked = Array.isArray(value) ? value : typeof value === "string" ? [value] : [];
  return (
    <div className="flex flex-col gap-2">
      {picks === 1 ? (
        <CourseSelect label={name} courses={items} value={picked[0] ?? null} onChange={onChange} />
      ) : (
        Array.from({ length: picks }, (_, i) => (
          <CourseSelect
            key={i}
            label={`${name} ${i + 1}`}
            courses={items}
            value={picked[i] ?? null}
            onChange={(code) => {
              const next = Array.from({ length: picks }, (_, n) => picked[n] ?? "");
              next[i] = code ?? "";
              onChange(next.filter(Boolean));
            }}
          />
        ))
      )}
      <InlineViolations report={report} codes={picked} />
    </div>
  );
}

function IbRow({
  title,
  courses,
  value,
  report,
  onChange,
}: {
  title: string;
  courses: IbCourseOption[];
  value: string | null;
  report: Report | null;
  onChange: (code: string | null) => void;
}) {
  const items = courses.flatMap((c) =>
    c.levels.map((l) => ({ code: l.code, runs: l.runs, label: `${c.name} ${l.level}` })),
  );
  return (
    <div className="flex flex-col gap-2">
      <CourseSelect label={title} courses={items} value={value} onChange={onChange} />
      <InlineViolations report={report} codes={value ? [value] : []} />
    </div>
  );
}

function InlineViolations({ report, codes }: { report: Report | null; codes: string[] }) {
  const found = violationsFor(report, codes);
  if (found.length === 0) return null;
  return (
    <ul className="flex flex-col gap-1 text-sm">
      {found.map((v, i) => (
        <li key={`${v.rule}-${i}`} className="flex items-start gap-2">
          <Badge variant={SEVERITY_STYLE[v.severity]}>{v.rule}</Badge>
          <span>{v.message}</span>
        </li>
      ))}
    </ul>
  );
}

function NewStudentForm({
  profile,
  grades,
  onChange,
}: {
  profile: Profile;
  grades: number[];
  onChange: (p: Profile) => void;
}) {
  const field = "flex flex-col gap-1";
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <div className={field}>
        <Label id="new-grade">Grade</Label>
        <Select
          items={grades.map((g) => ({ value: g, label: `Grade ${g}` }))}
          value={profile.grade}
          onValueChange={(v) => v && onChange({ ...profile, grade: Number(v) })}
        >
          <SelectTrigger aria-labelledby="new-grade">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {grades.map((g) => (
              <SelectItem key={g} value={g}>
                Grade {g}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className={field}>
        <Label id="new-residency">Residency</Label>
        <Select
          items={["SC", "PR", "International"].map((r) => ({ value: r, label: r }))}
          value={profile.residency}
          onValueChange={(v) => v && onChange({ ...profile, residency: v as Profile["residency"] })}
        >
          <SelectTrigger aria-labelledby="new-residency">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {["SC", "PR", "International"].map((r) => (
              <SelectItem key={r} value={r}>
                {r}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className={field}>
        <Label id="new-mtl">MTL status</Label>
        <Select
          items={["MTL", "MTL-in-lieu", "Exempt", "Not applicable"].map((m) => ({
            value: m,
            label: m,
          }))}
          value={profile.mtl_status}
          onValueChange={(v) =>
            v && onChange({ ...profile, mtl_status: v as Profile["mtl_status"] })
          }
        >
          <SelectTrigger aria-labelledby="new-mtl">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {["MTL", "MTL-in-lieu", "Exempt", "Not applicable"].map((m) => (
              <SelectItem key={m} value={m}>
                {m}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <div className={field}>
        <Label htmlFor="new-home">Home language</Label>
        <Input
          id="new-home"
          name="home-language"
          autoComplete="off"
          placeholder="e.g. Chinese…"
          value={profile.home_language ?? ""}
          onChange={(e) => onChange({ ...profile, home_language: e.target.value || null })}
        />
      </div>
    </div>
  );
}

function ReportPanel({
  report,
  cycle,
  saved,
  canSave,
  canApprove,
  softRules,
  reasons,
  onReason,
  onSave,
  onApprove,
  notice,
  isNew,
}: {
  report: Report | null;
  cycle: number;
  saved: { id: string; status: string } | null;
  canSave: boolean;
  canApprove: boolean;
  softRules: string[];
  reasons: Record<string, string>;
  onReason: (rule: string, text: string) => void;
  onSave: () => void;
  onApprove: () => void;
  notice: { kind: "ok" | "error"; text: string } | null;
  isNew: boolean;
}) {
  return (
    <Card className="h-fit lg:sticky lg:top-6">
      <CardHeader>
        <CardTitle>Rules check</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4" aria-live="polite">
        {!report ? (
          <p className="text-sm text-muted-foreground">Choose a student and programme to check.</p>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={STATUS[report.status].variant}>{STATUS[report.status].label}</Badge>
              {report.total_lessons !== null && (
                <span className="text-sm tabular-nums">
                  {report.total_lessons} / {cycle} lessons
                </span>
              )}
            </div>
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
          </>
        )}

        {isNew && report && (
          <p className="text-sm text-muted-foreground">
            A new student&apos;s choices can be checked, not saved.
          </p>
        )}

        {canSave && (
          <Button onClick={onSave} disabled={!report}>
            Save selection
          </Button>
        )}

        {saved && (
          <p className="text-sm">
            Request {saved.id}: {saved.status}
          </p>
        )}

        {canApprove && (
          <div className="flex flex-col gap-3">
            {softRules.map((rule) => (
              <div key={rule} className="flex flex-col gap-1">
                <Label htmlFor={`reason-${rule}`}>Override reason for {rule}</Label>
                <Input
                  id={`reason-${rule}`}
                  name={`reason-${rule}`}
                  autoComplete="off"
                  placeholder="Why this is acceptable…"
                  value={reasons[rule] ?? ""}
                  onChange={(e) => onReason(rule, e.target.value)}
                />
              </div>
            ))}
            <Button onClick={onApprove} disabled={report?.status === "fail"}>
              Approve selection
            </Button>
          </div>
        )}

        {notice && (
          <Alert variant={notice.kind === "error" ? "destructive" : "default"}>
            <AlertDescription>{notice.text}</AlertDescription>
          </Alert>
        )}
      </CardContent>
    </Card>
  );
}
