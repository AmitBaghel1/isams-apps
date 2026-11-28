/** The eight demo screens. Their content arrives ticket by ticket (docs/TICKETS.md). */

export type Screen = {
  slug: string; // "" is the dashboard at "/"
  title: string;
  summary: string;
  ticketDay: number;
};

export const SCREENS: Screen[] = [
  {
    slug: "",
    title: "Dashboard",
    summary: "Open requests, recent approvals, seat summary and demo scenarios.",
    ticketDay: 14,
  },
  {
    slug: "timetable",
    title: "Timetable viewer",
    summary: "Grid for a teacher, room, set or student, with Week A/B tabs.",
    ticketDay: 11,
  },
  {
    slug: "requests",
    title: "Change request",
    summary: "Request a room change, lesson move, swap or reassignment, with a live check.",
    ticketDay: 11,
  },
  {
    slug: "approvals",
    title: "Approval queue",
    summary: "Approve, override or reject requests, and check several together.",
    ticketDay: 12,
  },
  {
    slug: "selections",
    title: "Subject selection",
    summary: "Check a student's subject combination against the 2027 curriculum.",
    ticketDay: 7,
  },
  {
    slug: "moves",
    title: "Student moves",
    summary: "Move a student between sets, with seat and clash checks.",
    ticketDay: 8,
  },
  {
    slug: "placement",
    title: "New-student placement",
    summary: "Find every clash-free set combination for a new joiner.",
    ticketDay: 9,
  },
  {
    slug: "seats",
    title: "Seat board",
    summary: "Filled and remaining seats for every IGCSE and IB set.",
    ticketDay: 8,
  },
];

export function screenBySlug(slug: string): Screen {
  const screen = SCREENS.find((s) => s.slug === slug);
  if (!screen) throw new Error(`Unknown screen: ${slug}`);
  return screen;
}

export function screenHref(screen: Screen): string {
  return `/${screen.slug}`;
}
