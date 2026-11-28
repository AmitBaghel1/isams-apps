/** The eight demo screens. Their content arrives ticket by ticket (docs/TICKETS.md). */

import type { Role } from "@/lib/api";

const ALL: Role[] = ["timetabler", "igcse_coordinator", "ib_coordinator", "teacher"];
const STAFF: Role[] = ["timetabler", "igcse_coordinator", "ib_coordinator"];

export type Screen = {
  slug: string; // "" is the dashboard at "/"
  title: string;
  summary: string;
  ticketDay: number;
  /** Who sees it in the nav (BEHAVIOUR.md §2). The API enforces scope separately. */
  roles: Role[];
};

export const SCREENS: Screen[] = [
  {
    slug: "",
    title: "Dashboard",
    summary: "Open requests, recent approvals, seat summary and demo scenarios.",
    ticketDay: 14,
    roles: ALL,
  },
  {
    slug: "timetable",
    title: "Timetable viewer",
    summary: "Grid for a teacher, room, set or student, with Week A/B tabs.",
    ticketDay: 11,
    roles: ALL,
  },
  {
    slug: "requests",
    title: "Change request",
    summary: "Request a room change, lesson move, swap or reassignment, with a live check.",
    ticketDay: 11,
    roles: ["timetabler", "teacher"],
  },
  {
    slug: "approvals",
    title: "Approval queue",
    summary: "Approve, override or reject requests, and check several together.",
    ticketDay: 12,
    roles: STAFF,
  },
  {
    slug: "selections",
    title: "Subject selection",
    summary: "Check a student's subject combination against the 2027 curriculum.",
    ticketDay: 7,
    roles: STAFF,
  },
  {
    slug: "moves",
    title: "Student moves",
    summary: "Move a student between sets, with seat and clash checks.",
    ticketDay: 8,
    roles: STAFF,
  },
  {
    slug: "placement",
    title: "New-student placement",
    summary: "Find every clash-free set combination for a new joiner.",
    ticketDay: 9,
    roles: STAFF,
  },
  {
    slug: "seats",
    title: "Seat board",
    summary: "Filled and remaining seats for every IGCSE and IB set.",
    ticketDay: 8,
    roles: ALL,
  },
];

export function screenBySlug(slug: string): Screen {
  const screen = SCREENS.find((s) => s.slug === slug);
  if (!screen) throw new Error(`Unknown screen: ${slug}`);
  return screen;
}

export function screensFor(role: Role | undefined): Screen[] {
  // Before a user is chosen, show only the screens every role can open.
  return SCREENS.filter((s) => (role ? s.roles.includes(role) : s.roles === ALL));
}

export function screenHref(screen: Screen): string {
  return `/${screen.slug}`;
}
