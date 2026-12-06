"use client";

import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { type TimetableLesson, roomLabel } from "@/lib/api";
import { cn } from "@/lib/utils";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"] as const;
const PERIODS = [0, 1, 2, 3, 4, 5];

export const lessonKey = (l: { set: string; period_id: string }) => `${l.set}@${l.period_id}`;

/** A two-week timetable. `highlight` marks the lessons of some sets. With `onSelect` the
 * lessons are buttons; `selected` marks lessons by `lessonKey` and `target` outlines a period.
 * Lessons with approved changes not yet entered in iSAMS (`pending`) have an amber outline. */
export function TimetableGrid({
  lessons,
  highlight = [],
  onSelect,
  selected = [],
  target,
}: {
  lessons: TimetableLesson[];
  highlight?: string[];
  onSelect?: (lesson: TimetableLesson) => void;
  selected?: string[];
  target?: string | null;
}) {
  return (
    <Tabs defaultValue="A">
      <TabsList>
        <TabsTrigger value="A">Week A</TabsTrigger>
        <TabsTrigger value="B">Week B</TabsTrigger>
      </TabsList>
      {(["A", "B"] as const).map((week) => (
        <TabsContent key={week} value={week} className="overflow-x-auto">
          <table className="w-full min-w-[640px] table-fixed border-collapse text-xs">
            <caption className="sr-only">Week {week} timetable</caption>
            <thead>
              <tr>
                <th scope="col" className="w-14 p-1 text-left font-medium text-muted-foreground">
                  Period
                </th>
                {DAYS.map((d) => (
                  <th key={d} scope="col" className="p-1 text-left font-medium">
                    {d}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {PERIODS.map((p) => (
                <tr key={p}>
                  <th scope="row" className="p-1 text-left font-medium text-muted-foreground">
                    {p === 0 ? "Reg" : p}
                  </th>
                  {DAYS.map((d) => {
                    const here = lessons.filter(
                      (l) => l.week === week && l.day === d && l.period === p,
                    );
                    const pid = `${week}-${d.toUpperCase()}-P${p}`;
                    return (
                      <td
                        key={d}
                        className={cn(
                          "h-14 border p-1 align-top",
                          target === pid &&
                            "outline-2 -outline-offset-2 outline-dashed outline-primary",
                        )}
                      >
                        {here.map((l) => {
                          const body = (
                            <>
                              <div className="truncate font-medium">{l.course_name}</div>
                              <div className="truncate opacity-80">
                                {l.set} · {roomLabel(l.room)} · {l.teacher}
                              </div>
                            </>
                          );
                          const style = cn(
                            "block w-full rounded px-1 text-left",
                            l.pending &&
                              "outline-2 -outline-offset-2 outline-dashed outline-amber-500",
                            (highlight.includes(l.set) || selected.includes(lessonKey(l))) &&
                              "bg-primary text-primary-foreground",
                          );
                          return onSelect && p !== 0 ? (
                            <button
                              key={l.set}
                              type="button"
                              className={cn(
                                style,
                                "hover:ring-2 hover:ring-ring focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                              )}
                              aria-label={`${l.course_name} ${l.set}, ${l.period_id}, ${roomLabel(l.room, "") ? `room ${l.room}` : "no room"}, ${l.teacher}`}
                              aria-pressed={selected.includes(lessonKey(l))}
                              onClick={() => onSelect(l)}
                            >
                              {body}
                            </button>
                          ) : (
                            <div key={l.set} className={style}>
                              {body}
                            </div>
                          );
                        })}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </TabsContent>
      ))}
    </Tabs>
  );
}
