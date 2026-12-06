"use client";

import { useEffect, useState } from "react";

import { useDemoUser } from "@/components/demo-user";
import { LoadError, Loading } from "@/components/load-state";
import { SeatBar } from "@/components/seat-bar";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { type SeatRow, getSets } from "@/lib/api";

const GRADES = [7, 8, 9, 10, 11, 12];

/** Seat counts for every set. The flags come from the API; this screen only filters. */
export function SeatBoard() {
  const { me } = useDemoUser();
  const [grade, setGrade] = useState(9);
  const [rows, setRows] = useState<SeatRow[] | null>(null); // null while loading
  const [error, setError] = useState<unknown>(null);
  const [block, setBlock] = useState<string | null>(null);
  const [course, setCourse] = useState<string | null>(null);

  useEffect(() => {
    if (!me) return; // every call names the demo user
    let live = true;
    getSets({ grade })
      .then((r) => {
        if (!live) return;
        setRows(r);
        setError(null);
      })
      .catch((e: unknown) => live && setError(e));
    return () => {
      live = false;
    };
  }, [grade, me]);

  const all = rows ?? [];
  const blocks = [...new Set(all.map((r) => r.block ?? "No block"))].sort();
  const courses = [...new Map(all.map((r) => [r.course, r.course_name]))].sort((a, b) =>
    a[1].localeCompare(b[1]),
  );
  const shown = all.filter(
    (r) => (!block || (r.block ?? "No block") === block) && (!course || r.course === course),
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-4">
        <Filter
          id="seat-grade"
          label="Grade"
          value={String(grade)}
          options={GRADES.map((g) => ({ value: String(g), label: `Grade ${g}` }))}
          onChange={(v) => {
            setGrade(Number(v));
            setRows(null);
            setBlock(null);
            setCourse(null);
          }}
        />
        <Filter
          id="seat-block"
          label="Block"
          value={block}
          options={blocks.map((b) => ({ value: b, label: b }))}
          onChange={setBlock}
          clearable
        />
        <Filter
          id="seat-course"
          label="Course"
          value={course}
          options={courses.map(([code, name]) => ({ value: code, label: name }))}
          onChange={setCourse}
          clearable
        />
      </div>
      {error ? (
        <LoadError what="the seat board" error={error} />
      ) : !rows ? (
        <Loading what="sets" />
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No sets in Grade {grade}.</p>
      ) : (
        <>
          <p className="text-sm text-muted-foreground" aria-live="polite">
            {shown.length} sets · {shown.filter((r) => r.size >= r.capacity).length} full ·{" "}
            {shown.filter((r) => r.below_min).length} below minimum
          </p>
          <Card>
            <CardContent className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-sm">
                <caption className="sr-only">Seats by set</caption>
                <thead className="text-left text-muted-foreground">
                  <tr>
                    <th scope="col" className="py-2 font-medium">
                      Set
                    </th>
                    <th scope="col" className="py-2 font-medium">
                      Course
                    </th>
                    <th scope="col" className="py-2 font-medium">
                      Block
                    </th>
                    <th scope="col" className="w-1/3 py-2 font-medium">
                      Seats
                    </th>
                    <th scope="col" className="py-2 font-medium">
                      Flags
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {shown.map((r) => (
                    <tr key={r.code}>
                      <td className="py-2 font-mono text-xs">{r.code}</td>
                      <td className="py-2">{r.course_name}</td>
                      <td className="py-2 text-muted-foreground">{r.block ?? "—"}</td>
                      <td className="py-2">
                        <div className="flex items-center gap-2">
                          <SeatBar
                            size={r.size}
                            capacity={r.capacity}
                            minSize={r.min_size}
                            label={`${r.code}: ${r.size} of ${r.capacity} seats filled`}
                          />
                          <span className="w-14 shrink-0 text-right tabular-nums">
                            {r.size}/{r.capacity}
                          </span>
                        </div>
                      </td>
                      <td className="flex flex-wrap gap-1 py-2">
                        {r.size >= r.capacity && <Badge variant="destructive">full</Badge>}
                        {r.below_min && <Badge variant="outline">below min {r.min_size}</Badge>}
                        {r.unbalanced && <Badge variant="outline">unbalanced</Badge>}
                        {r.shares_with && <Badge variant="secondary">with {r.shares_with}</Badge>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}

function Filter({
  id,
  label,
  value,
  options,
  onChange,
  clearable,
}: {
  id: string;
  label: string;
  value: string | null;
  options: { value: string; label: string }[];
  onChange: (v: string | null) => void;
  clearable?: boolean;
}) {
  return (
    <div className="flex flex-col gap-1">
      <Label id={id}>{label}</Label>
      <Select items={options} value={value} onValueChange={(v) => onChange(v)}>
        <SelectTrigger aria-labelledby={id} className="w-52">
          <SelectValue placeholder="All" />
        </SelectTrigger>
        <SelectContent>
          {clearable && <SelectItem value={null}>All</SelectItem>}
          {options.map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
