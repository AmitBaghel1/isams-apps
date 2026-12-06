// Day 12b: the nine demo scenarios (docs/TICKETS.md, Day 14) clicked through on the real
// screens. Nothing here approves a request, so the seeded timetable is left as it was.
import { type Page, expect, test } from "@playwright/test";
import { API, lesson, openAs, pick, submitChange } from "./helpers";

// The "Rules check" panel (the header's health badge is a live region too).
const rulesCheck = (page: Page) =>
  page.locator("[aria-live=polite]").filter({ has: page.getByRole("button", { name: /Submit/ }) });

test("scenario 1: a booked lab is red, and a suggested free lab turns it green", async ({
  page,
}) => {
  await openAs(page, "teacher01", "/requests");
  await lesson(page, "9CHE-1", "B-MON-P2");
  await pick(page, "New room", /^L02 /);
  const check = rulesCheck(page);
  await expect(check.getByText("ROOM_FREE")).toBeVisible();
  const suggestions = check.getByRole("button", { name: /^L\d+ \(Science Lab/ });
  await expect(suggestions).toHaveCount(3);
  await suggestions.first().click();
  await expect(check.getByText("Passes every rule")).toBeVisible();
  await check.getByRole("button", { name: "Submit request" }).click();
  await expect(page.getByText(/R\d{4}/).first()).toBeVisible();
});

test("scenario 2: moving a lesson names the students it clashes for", async ({ page }) => {
  await openAs(page, "teacher02", "/requests");
  await pick(page, "Type of change", "Move the lesson");
  await lesson(page, "11ECOHL-1", "A-TUE-P5");
  await pick(page, "Move to period", "A-WED-P4");
  const check = rulesCheck(page);
  await expect(check.getByText("STUDENTS_FREE")).toBeVisible();
  await check.getByRole("button", { name: /A-FRI-P4 in 3G14/ }).click();
  await expect(check.getByText("Passes every rule")).toBeVisible();
});

test("scenario 3: a teacher's own swap is green", async ({ page }) => {
  await openAs(page, "teacher03", "/requests");
  await pick(page, "Type of change", "Swap with another lesson");
  await lesson(page, "7GEO-2", "A-TUE-P3");
  await lesson(page, "7HIS-2", "A-TUE-P5");
  await expect(rulesCheck(page).getByText("Passes every rule")).toBeVisible();
});

test("a teacher can't open another teacher's timetable", async ({ page }) => {
  await openAs(page, "teacher01", "/timetable");
  await page.getByLabel("Code").fill("T073");
  await expect(page.getByRole("alert").filter({ hasText: "can't act on" })).toContainText("T073");
});

test("scenario 4: an IGCSE choice that breaks the Options 1 rule is red", async ({ page }) => {
  await openAs(page, "igcsecoord", "/selections");
  await page.getByRole("button", { name: "New student" }).click();
  await pick(page, "Additional Language", /^Chinese \(L2\)/);
  await pick(page, "Options 1", /^Art /);
  await pick(page, "Options 2", /^Music /);
  await expect(page.getByText("IGCSE_OPT1_HUMANITY").first()).toBeVisible();
});

test("scenario 6: an SC student without an MTL is red for that reason only", async ({ page }) => {
  await openAs(page, "igcsecoord", "/selections");
  await page.getByRole("button", { name: "New student" }).click();
  await pick(page, "Additional Language", /^Spanish \(FL\)/);
  await pick(page, "Options 1", /^Economics /);
  await pick(page, "Options 2", /^Art /);
  await expect(page.getByText("LANG_MTL_SCPR").first()).toBeVisible();
  await expect(page.getByText("SEL_ONE_LANGUAGE")).toHaveCount(0);
  await expect(page.getByText("IGCSE_OPT1_HUMANITY")).toHaveCount(0);
});

test("scenario 5: an IB choice without Group 2 is red", async ({ page }) => {
  await openAs(page, "ibcoord", "/selections");
  await page.getByRole("button", { name: "New student" }).click();
  await pick(page, "Group 1: Studies in Language & Literature", "English Literature SL");
  await pick(page, "Group 3: Individuals & Societies", "Economics SL");
  await pick(page, "Group 4: Sciences", "Physics HL");
  await pick(page, "Group 5: Mathematics", /Analysis.*SL/);
  await pick(page, "Group 6: The Arts, or a second subject from Groups 1-4", "Chemistry HL");
  await expect(page.getByText("IB_GROUPS_1_TO_5").first()).toBeVisible();
});

test("scenario 7: a Korean IB student gets ranked placements", async ({ page }) => {
  await openAs(page, "ibcoord", "/placement");
  await pick(page, "Residency", "International");
  await pick(page, "MTL status", "Not applicable");
  await page.getByLabel("Home language").fill("Korean");
  await pick(page, "Group 1: Studies in Language & Literature", "English Literature SL");
  await pick(page, "Group 2: Language Acquisition", "Korean B SL");
  await pick(page, "Group 3: Individuals & Societies", "Economics HL");
  await pick(page, "Group 4: Sciences", "Chemistry HL");
  await pick(page, "Group 5: Mathematics", /Analysis.*SL/);
  await pick(page, "Group 6: The Arts, or a second subject from Groups 1-4", "Biology HL");
  await page.getByRole("button", { name: "Find placements" }).click();
  await expect(page.getByText(/^Top \d+ of \d+ combinations, best first\.$/)).toBeVisible();
});

test("scenario 8: a full set is red and the parallel set is suggested", async ({ page }) => {
  await openAs(page, "igcsecoord", "/moves");
  await page.getByLabel("Search by name or student ID").fill("S0445");
  await page.getByRole("list", { name: "Matching students" }).getByRole("button").first().click();
  await pick(page, "From set", /^9L2CHI-2/);
  await pick(page, "To set", /^9L2CHI-1/);
  const check = rulesCheck(page);
  await expect(check.getByText("SEAT_AVAILABLE")).toBeVisible();
  await expect(check.getByRole("button", { name: /9L2CHI-3/ })).toBeVisible();
});

test("scenario 9: two requests green alone are red together", async ({ page, request }) => {
  const change = (set: string) => ({ type: "room_change", set, period: "B-MON-P2", room: "L18" });
  const a = await submitChange(request, "timetabler", change("9CHE-1"));
  const b = await submitChange(request, "timetabler", change("8SCI-1"));
  try {
    await openAs(page, "timetabler", "/approvals");
    await page.getByRole("checkbox", { name: `Check ${a} together` }).click();
    await page.getByRole("checkbox", { name: `Check ${b} together` }).click();
    await page.getByRole("button", { name: "Check 2 together" }).click();
    await expect(
      page.getByText(`${b} passes alone but fails after ${a}: ROOM_FREE.`),
    ).toBeVisible();
  } finally {
    for (const id of [a, b]) {
      await request.post(`${API}/requests/${id}/reject`, {
        headers: { "X-Demo-User": "timetabler" },
        data: { reason: "e2e clean-up" },
      });
    }
  }
});

test("the role switcher changes who the app acts as", async ({ page }) => {
  await openAs(page, "teacher01", "/");
  await pick(page, "Demo user", "Timetabler");
  // Navigate in-app: page.goto would re-run openAs's init script and reset the user.
  await page.getByRole("link", { name: "Approval queue" }).click();
  await expect(page.getByRole("button", { name: /^Check\s.*together$/ })).toBeVisible();
});

// Bug found in the Day 14 rehearsal: a screen kept the last user's half-made change.
test("switching the demo user starts each screen afresh", async ({ page }) => {
  await openAs(page, "teacher01", "/requests");
  await page
    .getByRole("button", { name: /, A-(MON|TUE|WED|THU|FRI)-P\d, room / })
    .first()
    .click();
  await expect(page.getByText(/^Lesson: /)).toBeVisible();
  await pick(page, "Demo user", "Timetabler");
  await expect(page.getByText("Click the lesson to change.")).toBeVisible();
});

test("a coordinator's approval queue loads without the timetabler's change list", async ({
  page,
}) => {
  await openAs(page, "ibcoord", "/approvals");
  await expect(page.getByRole("heading", { name: "Approval queue" }).first()).toBeVisible();
  await expect(page.getByText("Change list for iSAMS")).toHaveCount(0);
  await expect(page.getByRole("alert").filter({ hasText: /can't|error/i })).toHaveCount(0);
});

// Rehearsal, 6 Dec 2026: the real school's PE lessons have no room; show "—", not NOROOM.
test("a lesson without a room shows a dash", async ({ page }) => {
  await page.route(/\/timetable\/teacher\/T999$/, (route) =>
    route.fulfill({
      json: {
        kind: "teacher",
        id: "T999",
        lessons: [
          {
            period_id: "A-MON-P1",
            week: "A",
            day: "Mon",
            period: 1,
            set: "9PE-1",
            course: "IG-PEC",
            course_name: "PE Core",
            teacher: "T999",
            room: "NOROOM",
          },
        ],
      },
    }),
  );
  await openAs(page, "timetabler", "/timetable");
  await page.getByLabel("Code").fill("T999");
  await expect(page.getByText("9PE-1 · — · T999")).toBeVisible();
  await expect(page.getByText(/NOROOM/)).toHaveCount(0);
});

// Day 14: the dashboard's reset and scenario buttons. Last, as the reset reloads the school.
async function resetDemo(page: Page) {
  await page.getByRole("button", { name: "Reset demo" }).click();
  await page.getByRole("button", { name: "Yes, reset" }).click();
  // Synthetic in CI; locally, the realistic school when its copy exists.
  await expect(
    page.getByText(/Reset done: the (synthetic|realistic) school, snapshot 1\./),
  ).toBeVisible({
    timeout: 60_000,
  });
}

test("reset clears requests, and scenario buttons open the right screen with what to click", async ({
  page,
}) => {
  test.setTimeout(180_000); // two reloads of the school
  await openAs(page, "timetabler", "/");
  await resetDemo(page);
  await expect(page.getByText("Open requests").locator("..")).toContainText("0");

  await page.getByRole("button", { name: "Room already booked" }).click();
  await expect(page).toHaveURL(/\/requests$/);
  const card = page.getByRole("region", { name: "Demo scenario" });
  await expect(card).toContainText("Scenario 1");
  await expect(card).toContainText("Expect: Red: ROOM_FREE");
  await expect(page.getByRole("combobox", { name: "Demo user" })).not.toHaveText(/Timetabler/);

  await card.getByRole("button", { name: "Back to the dashboard" }).click();
  await page.getByRole("button", { name: "Two requests, one room" }).click();
  await expect(page).toHaveURL(/\/approvals$/);
  await expect(card).toContainText("Scenario 9");
  // The reset restarted the IDs, so the button's two requests are R0001 and R0002.
  await expect(page.getByRole("row", { name: /R0001/ })).toBeVisible();
  await expect(page.getByRole("row", { name: /R0002/ })).toBeVisible();

  await card.getByRole("button", { name: "Back to the dashboard" }).click();
  await resetDemo(page);
});
