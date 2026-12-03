"use client";

import { useEffect, useState } from "react";

import { useDemoUser } from "@/components/demo-user";
import { PlacementResults } from "@/components/placement-results";
import { SelectionScreen } from "@/components/selection-screen";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { type Prefill, applyFindSets, findSets, getPrefill } from "@/lib/api";

/** New-student placement, or Find sets for an existing student's approved selection. */
export function PlacementScreen({ student }: { student?: string }) {
  const { me } = useDemoUser();
  if (!me) return null; // the form's starting grade depends on the demo user
  if (me.role === "teacher") {
    return (
      <Alert>
        <AlertTitle>Not available for your role</AlertTitle>
        <AlertDescription>Placements are made by coordinators and the timetabler.</AlertDescription>
      </Alert>
    );
  }
  if (student) return <FindSets key={`${me.username}-${student}`} studentId={student} />;
  // Remount per user, so a coordinator starts on a grade they cover.
  return <SelectionScreen key={me.username} placement initialGrade={me.grades[0] ?? 9} />;
}

function FindSets({ studentId }: { studentId: string }) {
  const [prefill, setPrefill] = useState<Prefill | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getPrefill(studentId)
      .then((p) => live && setPrefill(p))
      .catch((e: unknown) => live && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      live = false;
    };
  }, [studentId]);

  if (error) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{error}</AlertDescription>
      </Alert>
    );
  }
  if (!prefill) return <p className="text-sm text-muted-foreground">Loading {studentId}…</p>;
  const r = prefill.record;
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">
        {r.id} · {r.name ?? "—"} · Grade {r.grade} · form {r.tutor_group}
      </p>
      {!prefill.approved ? (
        <Alert>
          <AlertDescription>
            {studentId} has no approved subject selection. Approve one on Subject selection first.
          </AlertDescription>
        </Alert>
      ) : !prefill.differs ? (
        <Alert>
          <AlertDescription>
            {studentId}&apos;s approved choices already match their sets: nothing to move.
          </AlertDescription>
        </Alert>
      ) : (
        <PlacementResults
          title="Find sets for the approved choices"
          runLabel="Find sets"
          chooseLabel="Create set moves"
          disabled={false}
          run={() => findSets(studentId)}
          choose={async (sets) => {
            const { requests } = await applyFindSets(studentId, sets);
            const list = requests.map((q) => `${q.id} (${q.from_set} → ${q.to_set})`).join(", ");
            return `Created set-move request${requests.length === 1 ? "" : "s"} ${list} for the timetabler.`;
          }}
        />
      )}
    </div>
  );
}
