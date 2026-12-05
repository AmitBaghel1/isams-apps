import { type APIRequestContext, type Page, expect } from "@playwright/test";

export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** Open a screen as a demo user (the role switcher keeps the choice in localStorage). */
export async function openAs(page: Page, user: string, path: string) {
  await page.addInitScript((u) => localStorage.setItem("demoUser", u), user);
  await page.goto(path);
  await expect(page.getByRole("status").filter({ hasText: "API ok" })).toBeVisible();
}

/** Choose an option in a labelled select. */
export async function pick(page: Page, label: string, option: string | RegExp) {
  await page.getByRole("combobox", { name: label, exact: true }).click();
  await page.getByRole("option", { name: option }).first().click();
}

/** Click a lesson in a timetable grid, switching to its week first. */
export async function lesson(page: Page, set: string, period: string) {
  await page.getByRole("tab", { name: `Week ${period[0]}` }).click();
  await page.getByRole("button", { name: new RegExp(`${set}, ${period},`) }).click();
}

export async function submitChange(request: APIRequestContext, user: string, change: object) {
  const saved = await request.post(`${API}/requests`, {
    headers: { "X-Demo-User": user },
    data: { changes: [change] },
  });
  expect(saved.status()).toBe(201);
  return ((await saved.json()) as { id: string }).id;
}
