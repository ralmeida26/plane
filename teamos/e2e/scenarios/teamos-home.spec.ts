/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "../fixtures";
import type { Company } from "../fixtures";

/** Every person key of every company setup: each test runs in the projects whose company has that person. */
const companies = join(import.meta.dirname, "..", "companies");
const KEYS = [
  ...new Set(
    readdirSync(companies)
      .filter((name) => name.endsWith(".json"))
      .flatMap((name) => (JSON.parse(readFileSync(join(companies, name), "utf8")) as Company).people.map((p) => p.key))
  ),
];

/**
 * Each person of the company, as a member, an admin or a guest of its workspace: the TeamOS item in
 * Plane's sidebar opens the TeamOS home, which shows what our API says they may do there.
 */
for (const key of KEYS) {
  test(`the TeamOS home, as ${key}`, async ({ scenario, signedIn }) => {
    test.skip(!scenario.company.people.some((p) => p.key === key), `${scenario.company.id} has no ${key}`);
    const person = scenario.person(key);
    const page = await signedIn(key);

    await page.goto(`/${scenario.slug}/`);
    // Plane draws its sidebar twice: the one shown, and a "Sidebar peek view" copy kept hidden from
    // assistive technology. The role locator finds only the one shown.
    const item = page
      .getByRole("link", { name: "TeamOS", exact: true })
      .and(page.locator(`[href="/${scenario.slug}/teamos/"]`));
    await expect(item).toBeVisible();
    await item.click();
    await expect(page).toHaveURL(new RegExp(`/${scenario.slug}/teamos/?$`));
    await expect(item).toHaveAttribute("aria-current", "page");
    await expect(page.getByRole("heading", { level: 1, name: "TeamOS" })).toBeVisible();

    const access = page.locator("section", {
      has: page.getByRole("heading", { name: "Your access in this workspace" }),
    });
    await expect(access.locator("dl")).toBeVisible();
    const row = (label: string) =>
      access
        .locator("dl > div")
        .filter({ has: page.locator("dt").getByText(label, { exact: true }) })
        .locator("dd");
    await expect(row("Plane role")).toHaveText(person.expect.plane_role);
    await expect(row("In the org chart")).toHaveText(person.expect.chart);
    await Promise.all(
      Object.entries(person.expect.may).map(async ([permission, [answer, source]]) => {
        // Anchored, so that "Assign work" is not also "Reassign work".
        const line = row("You may").locator("li", { hasText: new RegExp(`^${permission}`) });
        await expect(line).toContainText(`(${source})`);
        await expect(line.getByLabel(answer === "yes" ? "Yes" : "No")).toBeVisible();
      })
    );
    await expect(row("You see the work of")).toHaveText(person.expect.sees);
    await expect(row("You may assign work to")).toHaveText(person.expect.assigns);
  });
}

test("the company setup is what it says", ({ scenario }) => {
  const company: Company = scenario.company;
  expect(company.people.filter((p) => p.plane_role === "admin")).toHaveLength(1);
  expect(company.people.some((p) => p.plane_role === "member")).toBe(true);
});
