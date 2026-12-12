/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import type { Locator, Page } from "@playwright/test";
import { expect, test } from "../fixtures";
import type { Company, CompanyPerson, Scenario, ScenarioPerson } from "../fixtures";

const companies = join(import.meta.dirname, "..", "companies");
const KEYS = [
  ...new Set(
    readdirSync(companies)
      .filter((name) => name.endsWith(".json"))
      .flatMap((name) => (JSON.parse(readFileSync(join(companies, name), "utf8")) as Company).people.map((p) => p.key))
  ),
];

type CompanyRole = { name: string; department: string; reports_to?: string };

const fullName = (person: CompanyPerson) => `${person.first_name} ${person.last_name ?? ""}`.trim();
const mayEdit = (person: ScenarioPerson) => person.expect.may["Edit the org chart"]?.[0] === "yes";
const roles = (scenario: Scenario) => scenario.company.roles as CompanyRole[];
/** Who holds a role in the company setup. */
const holder = (scenario: Scenario, role: string | undefined) => scenario.people.find((p) => role && p.role === role);

/** Opens People from Plane's sidebar. */
async function openPeople(page: Page, scenario: Scenario) {
  await page.goto(`/${scenario.slug}/teamos/`);
  const item = page
    .getByRole("link", { name: "People", exact: true })
    .and(page.locator(`[href="/${scenario.slug}/teamos/people/"]`));
  await item.click();
  await expect(page).toHaveURL(new RegExp(`/${scenario.slug}/teamos/people/?$`));
  await expect(item).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("heading", { level: 1, name: "People" })).toBeVisible();
  return page.getByRole("region", { name: "People in the chart" });
}

/** A fact of a profile, or of the review ("Role", "Manager", …). */
const fact = (page: Page, label: string, scope: Page | Locator = page) =>
  scope
    .locator("dl > div")
    .filter({ has: page.locator("dt").getByText(label, { exact: true }) })
    .locator("dd");

/**
 * Each person reads who is in the chart, and only those who may edit it can add someone; a person in
 * the chart opens their own profile, which shows their role, their manager and their own email.
 */
for (const key of KEYS) {
  test(`People, as ${key}`, async ({ scenario, signedIn }) => {
    test.skip(!scenario.company.people.some((p) => p.key === key), `${scenario.company.id} has no ${key}`);
    const person = scenario.person(key);
    const page = await signedIn(key);

    const list = await openPeople(page, scenario);
    const inChart = scenario.people.filter((p) => p.role).map(fullName);
    await expect(list.locator("tbody tr > :first-child a")).toHaveText(inChart.toSorted((a, b) => a.localeCompare(b)));
    await expect(page.getByRole("button", { name: "Add a person" })).toHaveCount(mayEdit(person) ? 1 : 0);
    if (!person.role) return;

    await list
      .getByRole("link", { name: fullName(person), exact: true })
      .first()
      .click();
    await expect(page.getByRole("heading", { level: 1, name: fullName(person) })).toBeVisible();
    await expect(fact(page, "Role")).toHaveText(person.role);
    const reportsTo = roles(scenario).find((r) => r.name === person.role)?.reports_to;
    const manager = holder(scenario, reportsTo);
    await expect(fact(page, "Manager")).toHaveText(manager ? fullName(manager) : "No one");
    await expect(fact(page, "Email")).toHaveText(person.email);
  });
}

/**
 * Someone who may edit the chart adds the member who is not in it yet, reviews where they land and who
 * their manager will be, and renames them. They start later, so the chart of today, which the other
 * scenarios of this workspace read, stays as the company setup says.
 */
test("People, added and changed by an editor", async ({ scenario, signedIn }) => {
  const editor =
    scenario.people.find((p) => mayEdit(p) && p.plane_role !== "admin") ?? scenario.people.find((p) => mayEdit(p));
  if (!editor) throw new Error(`${scenario.company.id} has nobody who may edit the org chart.`);
  const outside = scenario.people.filter((p) => !p.role && p.key !== editor.key);
  const newcomer = outside.find((p) => p.plane_role === "member") ?? outside[0];
  if (!newcomer) throw new Error(`${scenario.company.id} has no member outside the chart to add.`);
  const role = roles(scenario).findLast((r) => holder(scenario, r.reports_to));
  if (!role) throw new Error(`${scenario.company.id} has no role whose manager is in the chart.`);
  const manager = holder(scenario, role.reports_to)!;
  const later = new Date(Date.now() + 30 * 24 * 3600 * 1000).toISOString().slice(0, 10);
  const page = await signedIn(editor.key);

  const list = await openPeople(page, scenario);
  await page.getByRole("button", { name: "Add a person" }).click();
  const dialog = page.getByRole("dialog", { name: "Add a person to the chart" });
  await dialog.getByRole("combobox", { name: "Member of the workspace" }).click();
  await page.getByRole("option", { name: `${fullName(newcomer)} (${newcomer.email})`, exact: true }).click();
  await expect(dialog.getByLabel("Name in the chart")).toHaveValue(fullName(newcomer));
  await dialog.getByRole("combobox", { name: "Role" }).click();
  await page.getByRole("option", { name: `${role.name} · ${role.department}`, exact: true }).click();
  await dialog.getByLabel("Start date").fill(later);
  await dialog.getByRole("button", { name: "Review" }).click();

  // The review: nothing is saved yet.
  const review = page.getByRole("dialog", { name: `Review: ${fullName(newcomer)}` });
  await expect(fact(page, "Role", review)).toHaveText(role.name);
  await expect(fact(page, "Manager", review)).toHaveText(`${fullName(manager)} (${role.reports_to})`);
  await review.getByRole("button", { name: "Add the person" }).click();

  await expect(page).toHaveURL(new RegExp(`/${scenario.slug}/teamos/people/[0-9a-f-]{36}/?$`));
  const heading = page.getByRole("heading", { level: 1 });
  await expect(heading).toContainText(fullName(newcomer));
  await expect(heading).toContainText("Starts ");
  await expect(fact(page, "Role")).toHaveText(role.name);
  await expect(fact(page, "Manager")).toHaveText(fullName(manager));

  await page.getByRole("button", { name: `Change ${fullName(newcomer)}` }).click();
  const change = page.getByRole("dialog", { name: `Change ${fullName(newcomer)}` });
  await change.getByLabel("Name in the chart").fill(`${fullName(newcomer)} Jr`);
  await change.getByRole("button", { name: "Review" }).click();
  await expect(page.getByText("Their place in the chart stays as it is.")).toBeVisible();
  await page.getByRole("button", { name: "Save the change" }).click();
  await expect(heading).toContainText(`${fullName(newcomer)} Jr`);

  // On the list, for whoever may edit the chart, with the day they start.
  await page.getByRole("link", { name: "People", exact: true }).first().click();
  const row = list.getByRole("row", { name: new RegExp(`${fullName(newcomer)} Jr`) });
  await expect(row).toContainText("Starts ");
});
