/** Calls to the FastAPI rules engine. The frontend never decides validity itself. */

import { supabase } from "@/lib/supabase";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Health = {
  status: "ok";
  db: "ok" | "down";
  snapshot_version: number | null;
  llm: boolean; // day 13: a Gemini key is set
};

export type Role = "timetabler" | "igcse_coordinator" | "ib_coordinator" | "teacher";

export type DemoUser = {
  username: string;
  display_name: string;
  role: Role;
  teacher_code: string | null;
  grades: number[];
};

// The role switcher's choice, sent on every call. A demo mechanism, not real authentication.
let demoUser: string | null = null;

/** Who is calling: the role switcher's choice, plus the sign-in token on the live site. */
async function addUser(headers: Headers): Promise<void> {
  if (demoUser) headers.set("X-Demo-User", demoUser);
  const session = supabase && (await supabase.auth.getSession()).data.session;
  if (session) headers.set("Authorization", `Bearer ${session.access_token}`);
}

export function setDemoUser(username: string | null) {
  demoUser = username;
}

/** An API error with its status and body (e.g. a 409 carries the report that blocked it). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly body: { detail?: string; report?: Report } | null,
  ) {
    super(body?.detail ?? `API returned ${status}`);
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  await addUser(headers);
  if (init.body) headers.set("Content-Type", "application/json");
  const response = await fetch(`${API_URL}${path}`, { cache: "no-store", ...init, headers });
  if (!response.ok) {
    throw new ApiError(response.status, await response.json().catch(() => null));
  }
  return (await response.json()) as T;
}

function post<T>(path: string, body: unknown): Promise<T> {
  return apiFetch<T>(path, { method: "POST", body: JSON.stringify(body) });
}

export function getHealth(signal?: AbortSignal): Promise<Health> {
  return apiFetch<Health>("/health", { signal });
}

export function getDemoUsers(): Promise<DemoUser[]> {
  return apiFetch<DemoUser[]>("/demo/users");
}

export function getMe(): Promise<DemoUser> {
  return apiFetch<DemoUser>("/me");
}

// ---------------------------------------------------------------- reports and selections

export type Severity = "hard" | "soft" | "info";

export type Violation = { rule: string; severity: Severity; message: string; entities: string[] };

export type Report = {
  status: "pass" | "warn" | "fail";
  snapshot_version: number;
  violations: Violation[];
  total_lessons: number | null;
};

export type Choices = Record<string, string | string[] | boolean | null>;

export type Profile = {
  grade: number;
  residency: "SC" | "PR" | "International";
  mtl_status: "MTL" | "MTL-in-lieu" | "Exempt" | "Not applicable";
  home_language: string | null;
};

export type SelectionRequest = {
  student_id?: string;
  student?: Profile;
  programme: string;
  choices: Choices;
};

export type StudentHit = {
  id: string;
  name: string | null;
  grade: number;
  programme: string;
  tutor_group: string | null;
  band: string | null;
};

export type StudentRecord = StudentHit & {
  residency: string;
  mtl_status: string;
  home_language: string | null;
};

export type Prefill = {
  student_id: string;
  programme: string;
  choices: Choices;
  record: StudentRecord;
  approved: { programme: string; choices: Choices } | null;
  differs: boolean; // the approved choices differ from the student's sets: offer Find sets
};

export type CourseOption = {
  code: string;
  name: string;
  lessons: number;
  runs: boolean;
  language: string | null;
  home_language: boolean;
};

export type IbCourseOption = {
  name: string;
  levels: { level: "HL" | "SL"; code: string; runs: boolean }[];
};

export type Slot = {
  name: string;
  title: string;
  picks: number;
  courses: (CourseOption | IbCourseOption)[];
};

export type SelectionOptions = {
  programme: string;
  name: string;
  cycle_lessons: number;
  fixed: { name: string; lessons: number }[];
  eal: boolean;
  ib: boolean;
  slots: Slot[];
};

export function searchStudents(q: string): Promise<StudentHit[]> {
  return apiFetch(`/students?q=${encodeURIComponent(q)}`);
}

export function getPrefill(studentId: string): Promise<Prefill> {
  return apiFetch(`/students/${encodeURIComponent(studentId)}/selection`);
}

export function getSelectionOptions(programme: string): Promise<SelectionOptions> {
  return apiFetch(`/selections/options/${encodeURIComponent(programme)}`);
}

export function validateSelection(request: SelectionRequest): Promise<Report> {
  return post("/selections/validate", request);
}

export function saveSelection(request: SelectionRequest): Promise<{ id: string; report: Report }> {
  return post("/selections", request);
}

export function approveSelection(
  id: string,
  reasons: Record<string, string>,
): Promise<{ id: string; status: string; report: Report }> {
  return post(`/selections/${encodeURIComponent(id)}/approve`, { reasons });
}

// ---------------------------------------------------------------- set moves and seats (day 8)

export type Suggestion = { kind: string; detail: string; entities: string[] };

export type MoveReport = Report & { suggestions: Suggestion[] };

export type SetCount = {
  code: string;
  course: string;
  before: number;
  after: number;
  capacity: number;
  min_size: number;
};

export type MoveCheck = { report: MoveReport; sets: SetCount[] };

export type MoveRequest = { from_set: string; to_set: string };

export type SeatRow = {
  code: string;
  course: string;
  course_name: string;
  grade: number;
  block: string | null;
  teacher: string | null;
  room: string | null;
  size: number;
  capacity: number;
  min_size: number;
  below_min: boolean;
  unbalanced: boolean;
  shares_with: string | null;
};

export type TimetableLesson = {
  period_id: string;
  week: "A" | "B";
  day: "Mon" | "Tue" | "Wed" | "Thu" | "Fri";
  period: number; // 0 is registration
  set: string;
  course: string;
  course_name: string;
  teacher: string;
  room: string;
  pending?: boolean; // approved, not yet entered in iSAMS (day 12)
};

/** Lessons with no room (e.g. PE outdoors) sit in this placeholder room (backend NO_ROOM). */
const NO_ROOM = "NOROOM";

export function roomLabel(room: string, none = "—"): string {
  return room === NO_ROOM ? none : room;
}

export type StudentTimetable = { student_id: string; sets: string[]; lessons: TimetableLesson[] };

export function validateMove(studentId: string, move: MoveRequest): Promise<MoveCheck> {
  return post(`/students/${encodeURIComponent(studentId)}/move/validate`, move);
}

export function submitMove(
  studentId: string,
  move: MoveRequest,
): Promise<{ id: string; report: MoveReport }> {
  return post(`/students/${encodeURIComponent(studentId)}/move`, move);
}

export function getSets(filter: {
  grade?: number;
  course?: string;
  block?: string;
}): Promise<SeatRow[]> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filter)) if (value) params.set(key, String(value));
  return apiFetch(`/sets?${params}`);
}

export function getStudentTimetable(studentId: string): Promise<StudentTimetable> {
  return apiFetch(`/timetable/student/${encodeURIComponent(studentId)}`);
}

// ---------------------------------------------------------------- placement (day 9)

export type PlacedSet = {
  code: string;
  course: string;
  course_name: string;
  size: number;
  capacity: number;
  joining: boolean;
};

export type PlacementResult = {
  rank: number;
  sets: PlacedSet[];
  report: Report;
  lessons: TimetableLesson[];
};

export type PlacementSearch = {
  report: Report; // the selection itself
  required: string[];
  no_set: string[]; // required courses with no set this year
  results: PlacementResult[];
  searched?: number;
};

export function searchPlacement(request: SelectionRequest): Promise<PlacementSearch> {
  return post("/placement/search", request);
}

export function savePlacement(
  request: SelectionRequest,
  sets: string[],
): Promise<{ id: string; report: Report }> {
  return post("/placement", { request, sets });
}

export function findSets(studentId: string): Promise<PlacementSearch> {
  return post(`/students/${encodeURIComponent(studentId)}/find-sets`, {});
}

export function applyFindSets(
  studentId: string,
  sets: string[],
): Promise<{ requests: { id: string; from_set: string; to_set: string; report: Report }[] }> {
  return post(`/students/${encodeURIComponent(studentId)}/find-sets/apply`, { sets });
}

// ---------------------------------------------------------------- timetable changes (days 10-11)

export type TimetableKind = "teacher" | "room" | "set" | "student";

export type Timetable = { kind: TimetableKind; id: string; lessons: TimetableLesson[] };

export type RoomOption = { code: string; type: string; capacity: number; block: string };

export type TimetableOptions = { rooms: RoomOption[]; teachers: string[]; periods: string[] };

export type LessonRef = { set: string; period: string };

export type TimetableChange =
  | ({ type: "room_change"; room: string } & LessonRef)
  | ({ type: "lesson_move"; to_period: string; room?: string } & LessonRef)
  | { type: "lesson_swap"; a: LessonRef; b: LessonRef }
  | ({ type: "reassign"; teacher: string } & LessonRef);

export function getTimetable(kind: TimetableKind, id: string): Promise<Timetable> {
  return apiFetch(`/timetable/${kind}/${encodeURIComponent(id)}`);
}

export function getTimetableOptions(): Promise<TimetableOptions> {
  return apiFetch("/timetable/options");
}

export function validateChange(change: TimetableChange): Promise<MoveReport> {
  return post("/requests/validate", { changes: [change] });
}

export function submitChange(change: TimetableChange): Promise<{ id: string; report: MoveReport }> {
  return post("/requests", { changes: [change] });
}

// ---------------------------------------------------------------- approvals (day 12)

export type RequestType =
  | "room_change"
  | "lesson_move"
  | "lesson_swap"
  | "teacher_reassign"
  | "set_move"
  | "new_student"
  | "subject_selection";

export type RequestStatus = "submitted" | "approved" | "rejected" | "applied";

export type QueueItem = {
  id: string;
  type: RequestType;
  summary: string;
  requested_by: string;
  status: RequestStatus;
  created_at: string;
  snapshot_version: number | null;
  report: MoveReport | null; // as checked when submitted
  current: MoveReport | null; // re-checked now, when the timetable has moved on
  decided_by: string | null;
  decision_reason: string | null;
};

export type BatchResult = {
  status: Report["status"];
  snapshot_version: number;
  requests: { id: string; alone: Report; together: Report }[];
};

export type ChangeRow = {
  id: number;
  request_id: string;
  seq: number;
  description: string;
  fields: Record<string, string | null>;
  approved_at: string;
  applied_at: string | null;
  applied_by: string | null;
};

export type Seen = { seen_version: number; seen_status: Report["status"] };

export function getQueue(filter: { type?: string; status?: string }): Promise<QueueItem[]> {
  const params = new URLSearchParams();
  if (filter.type) params.set("type", filter.type);
  if (filter.status) params.set("status", filter.status);
  return apiFetch(`/requests?${params}`);
}

export function batchValidate(ids: string[]): Promise<BatchResult> {
  return post("/requests/batch/validate", { ids });
}

export function approveRequest(id: string, seen: Seen): Promise<{ snapshot_version: number }> {
  return post(`/requests/${id}/approve`, seen);
}

export function overrideRequest(
  id: string,
  reasons: Record<string, string>,
  seen: Seen,
): Promise<{ snapshot_version: number }> {
  return post(`/requests/${id}/override`, { reasons, ...seen });
}

export function rejectRequest(id: string, reason: string): Promise<unknown> {
  return post(`/requests/${id}/reject`, { reason });
}

export function getChanges(): Promise<ChangeRow[]> {
  return apiFetch("/changes");
}

export function markApplied(id: number): Promise<{ request_applied: boolean }> {
  return post(`/changes/${id}/applied`, {});
}

/** The CSV carries the demo user's header, so it's fetched rather than linked. */
export async function downloadChangesCsv(): Promise<Blob> {
  const headers = new Headers();
  await addUser(headers);
  const response = await fetch(`${API_URL}/export/changes.csv`, { headers, cache: "no-store" });
  if (!response.ok) throw new ApiError(response.status, null);
  return response.blob();
}

// ---------------------------------------------------------------- day 13: LLM

export type ParseResult =
  | { kind: "change"; change: TimetableChange }
  | { kind: "question"; question: string; candidates: { set: string; period: string }[] };

/** Plain English to a structured change or a question. The API resolves every ID. */
export function parseRequest(text: string): Promise<ParseResult> {
  return post<ParseResult>("/llm/parse", { text });
}

export type Explanation = { text: string; source: "llm" | "rules" };

/** A report in plain English; the API falls back to the rule messages if needed. */
export function explainReport(report: Report): Promise<Explanation> {
  return post<Explanation>("/llm/explain", { report });
}

// ---------------------------------------------------------------- day 14: demo controls

export type DemoScenario = {
  n: number;
  title: string;
  user: string; // the demo user to act as
  screen: string; // screen slug to open
  steps: string[];
  expect: string;
  requests: string[]; // requests the button submitted (scenario 9)
  student: string | null; // scenario 8's student
};

/** Timetabler only: reload the demo school, clear requests, snapshot back to 1. */
export function resetDemo(): Promise<{ school: string; snapshot_version: number }> {
  return post("/demo/reset", {});
}

/** Timetabler only: set up scenario n and say who to act as and what to click. */
export function runScenario(n: number): Promise<DemoScenario> {
  return post(`/demo/scenario/${n}`, {});
}
