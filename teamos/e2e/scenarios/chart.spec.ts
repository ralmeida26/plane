/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";
import type { Company, Scenario, ScenarioPerson } from "../fixtures";

const companies = join(import.meta.dirname, "..", "companies");
const KEYS = [
  ...new Set(
    readdirSync(companies)
      .filter((name) => name.endsWith(".json"))
      .flatMap((name) => (JSON.parse(readFileSync(join(companies, name), "utf8")) as Company).people.map((p) => p.key))
  ),
];

type CompanyRole = { name: string; department: string; reports_to?: string };

const fullName = (person: ScenarioPerson) => `${person.first_name} ${person.last_name ?? ""}`.trim();
const roles = (scenario: Scenario) => scenario.company.roles as CompanyRole[];
/** Who holds a role in the company setup. */
const holder = (scenario: Scenario, role: string | undefined) => scenario.people.find((p) => role && p.role === role);
/** Who a person reports to: whoever holds the role their role reports to. */
const managerOf = (scenario: Scenario, person: ScenarioPerson) =>
  holder(scenario, roles(scenario).find((role) => role.name === person.role)?.reports_to);
/** How many managers are above a person. */
const managersAbove = (scenario: Scenario, person: ScenarioPerson) => {
  let count = 0;
  for (let m = managerOf(scenario, person); m; m = managerOf(scenario, m)) count += 1;
  return count;
};

/** Opens My chart from Plane's sidebar. */
async function openChart(page: Page, scenario: Scenario) {
  await page.goto(`/${scenario.slug}/teamos/`);
  const item = page
    .getByRole("link", { name: "My chart", exact: true })
    .and(page.locator(`[href="/${scenario.slug}/teamos/chart/"]`));
  await item.click();
  await expect(page).toHaveURL(new RegExp(`/${scenario.slug}/teamos/chart/?$`));
  await expect(item).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("heading", { level: 1, name: "My chart" })).toBeVisible();
  return page.getByRole("list", { name: "Org chart" });
}

/** The card the chart is centred on. */
const centred = (page: Page) => page.locator('[aria-current="true"]');

/**
 * Each person opens My chart centred on themselves, with their manager above and their direct reports
 * below; someone outside the chart is told so and sees it from the top.
 */
for (const key of KEYS) {
  test(`My chart, as ${key}`, async ({ scenario, signedIn }) => {
    test.skip(!scenario.company.people.some((p) => p.key === key), `${scenario.company.id} has no ${key}`);
    const person = scenario.person(key);
    const page = await signedIn(key);

    const tree = await openChart(page, scenario);
    const centreOn = (p: ScenarioPerson) => tree.getByRole("button", { name: `Centre the chart on ${fullName(p)}` });
    await expect(page.getByRole("button", { name: "Centre on me" })).toBeDisabled();
    if (!person.role) {
      await expect(
        page.getByRole("status").filter({ hasText: "You are not in the org chart, so it is shown from the top." })
      ).toBeVisible();
      const top = holder(scenario, roles(scenario).find((role) => !role.reports_to)?.name);
      if (!top) throw new Error(`${scenario.company.id} has nobody at the top of its chart.`);
      await expect(centred(page)).toContainText(fullName(top));
      return;
    }
    await expect(centred(page)).toContainText(`${fullName(person)} (you)`);
    await expect(centred(page)).toContainText(person.role);
    await expect(centred(page).getByRole("link", { name: "Profile" })).toHaveAttribute(
      "href",
      new RegExp(`/${scenario.slug}/teamos/people/[0-9a-f-]+/$`)
    );
    const manager = managerOf(scenario, person);
    if (manager) await expect(centreOn(manager)).toBeVisible();
    const reports = scenario.people.filter((p) => p.role && managerOf(scenario, p)?.key === key);
    await Promise.all(reports.map((report) => expect(centreOn(report)).toBeVisible()));
  });
}

/**
 * From the bottom of the chart: View up shows the next manager, a name centres the chart on them (a
 * department starts under them in its own box), View down reaches back to the reader, Centre on me
 * returns, and an address of someone not in the chart says so.
 */
test("My chart, up, down and centred on someone", async ({ scenario, signedIn }) => {
  const person = scenario.people
    .filter((p) => p.role)
    .toSorted((a, b) => managersAbove(scenario, b) - managersAbove(scenario, a))[0];
  test.skip(!person || managersAbove(scenario, person) < 2, `${scenario.company.id} has no chart two managers deep`);
  const manager = managerOf(scenario, person)!;
  const top = managerOf(scenario, manager)!;
  const page = await signedIn(person.key);
  const tree = await openChart(page, scenario);
  const centreOn = (p: ScenarioPerson) => tree.getByRole("button", { name: `Centre the chart on ${fullName(p)}` });

  await expect(centreOn(manager)).toBeVisible();
  await expect(centreOn(top)).toHaveCount(0);
  await page.getByRole("button", { name: "View up" }).click();
  await expect(page).toHaveURL(/[?&]up=2(&|$)/);
  await expect(centreOn(top)).toBeVisible();
  if (managersAbove(scenario, person) === 2) await expect(page.getByRole("button", { name: "View up" })).toBeDisabled();

  await centreOn(top).click();
  await expect(page).toHaveURL(/[?&]focus=[0-9a-f-]+&up=1&down=1$/);
  await expect(centred(page)).toContainText(fullName(top));
  await expect(centreOn(person)).toHaveCount(0);
  const topRole = roles(scenario).find((role) => role.name === top.role)!;
  const other = roles(scenario).find(
    (role) => role.reports_to === topRole.name && role.department !== topRole.department
  );
  if (other) await expect(tree.getByText(other.department, { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "View down" }).click();
  await expect(centreOn(person)).toBeVisible();

  await page.getByRole("button", { name: "Centre on me" }).click();
  await expect(centred(page)).toContainText(`${fullName(person)} (you)`);
  await expect(page.getByRole("button", { name: "Centre on me" })).toBeDisabled();

  await page.goto(`/${scenario.slug}/teamos/chart/?focus=00000000-0000-0000-0000-000000000000`);
  await expect(
    page.getByRole("status").filter({ hasText: "The person in this address is not in the org chart today." })
  ).toBeVisible();
  await expect(centred(page)).toContainText(fullName(person));
  await centred(page).getByRole("link", { name: "Profile" }).click();
  await expect(page.getByRole("heading", { level: 1, name: fullName(person) })).toBeVisible();
});
