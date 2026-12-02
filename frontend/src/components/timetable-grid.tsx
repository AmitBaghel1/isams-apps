"use client";

import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { TimetableLesson } from "@/lib/api";
import { cn } from "@/lib/utils";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"] as const;
const PERIODS = [0, 1, 2, 3, 4, 5];

/** A read-only two-week timetable. `highlight` marks the lessons of some sets. */
export function TimetableGrid({
  lessons,
  highlight = [],
}: {
  lessons: TimetableLesson[];
  highlight?: string[];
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
                    return (
                      <td key={d} className="h-14 border p-1 align-top">
                        {here.map((l) => (
                          <div
                            key={l.set}
                            className={cn(
                              "rounded px-1",
                              highlight.includes(l.set) && "bg-primary text-primary-foreground",
                            )}
                          >
                            <div className="truncate font-medium">{l.course_name}</div>
                            <div className="truncate opacity-80">
                              {l.set} · {l.room} · {l.teacher}
                            </div>
                          </div>
                        ))}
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
