/** Calls to the FastAPI rules engine. The frontend never decides validity itself. */

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Health = {
  status: "ok";
  db: "ok" | "down";
  snapshot_version: number | null;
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

export function setDemoUser(username: string | null) {
  demoUser = username;
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (demoUser) headers.set("X-Demo-User", demoUser);
  const response = await fetch(`${API_URL}${path}`, { cache: "no-store", ...init, headers });
  if (!response.ok) {
    throw new Error(`API returned ${response.status}`);
  }
  return (await response.json()) as T;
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
