"use client";

import { useEffect, useState } from "react";

import { useDemoUser } from "@/components/demo-user";
import { useDebounced } from "@/components/selection-screen";
import { TimetableGrid } from "@/components/timetable-grid";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ApiError, type Timetable, type TimetableKind, getTimetable } from "@/lib/api";

const KINDS: { value: TimetableKind; label: string; hint: string }[] = [
  { value: "teacher", label: "Teacher", hint: "e.g. T101" },
  { value: "set", label: "Set", hint: "e.g. 9CHE-1" },
  { value: "room", label: "Room", hint: "e.g. L01" },
  { value: "student", label: "Student", hint: "e.g. S0412" },
];

/** Read-only timetables. The API enforces each role's scope (a 403 shows as a message). */
export function TimetableViewer() {
  const { me } = useDemoUser();
  const [kind, setKind] = useState<TimetableKind>("teacher");
  const [typed, setTyped] = useState<string | null>(null);
  // A teacher starts on their own timetable.
  const id = typed ?? (kind === "teacher" ? (me?.teacher_code ?? "") : "");
  const [shown, setShown] = useState<Timetable | null>(null);
  const [error, setError] = useState<string | null>(null);

  const key = useDebounced(id.trim().toUpperCase(), 300);
  useEffect(() => {
    if (!key) return;
    let live = true;
    getTimetable(kind, key)
      .then((t) => {
        if (!live) return;
        setShown(t);
        setError(null);
      })
      .catch((e: unknown) => {
        if (!live) return;
        setShown(null);
        setError(e instanceof ApiError || e instanceof Error ? e.message : String(e));
      });
    return () => {
      live = false;
    };
  }, [kind, key, me?.username]);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Timetable</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="grid gap-4 sm:grid-cols-[200px_minmax(0,1fr)]">
          <div className="flex flex-col gap-1">
            <Label id="tt-kind">Show</Label>
            <Select
              items={KINDS}
              value={kind}
              onValueChange={(v) => v && setKind(v as TimetableKind)}
            >
              <SelectTrigger aria-labelledby="tt-kind" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {KINDS.map((k) => (
                  <SelectItem key={k.value} value={k.value}>
                    {k.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="tt-id">Code</Label>
            <Input
              id="tt-id"
              name="tt-id"
              autoComplete="off"
              spellCheck={false}
              placeholder={KINDS.find((k) => k.value === kind)?.hint}
              value={id}
              onChange={(e) => setTyped(e.target.value)}
            />
          </div>
        </div>
        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
        {shown && !error && (
          <>
            <p className="text-sm text-muted-foreground">
              {shown.lessons.length} lessons over the two-week cycle for {shown.id}.
              {shown.lessons.some((l) => l.pending) &&
                " Lessons with a dashed amber outline have approved changes not yet entered in iSAMS."}
            </p>
            <TimetableGrid lessons={shown.lessons} />
          </>
        )}
      </CardContent>
    </Card>
  );
}
