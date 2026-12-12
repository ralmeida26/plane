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

type Named = { name: string; rank?: number };

const mayEdit = (person: ScenarioPerson) => person.expect.may["Edit the org chart"]?.[0] === "yes";

/** What the page says to someone who may not edit the chart, as our API words it (permissions.py). */
const refusalFor = (person: ScenarioPerson) =>
  person.role
    ? `You may not edit the org chart: your role, ${person.role}, does not allow it.`
    : "You may not edit the org chart: you are not in this workspace's org chart.";

/** Opens Org structure from Plane's sidebar; an editor then opens one of its tabs (Roles is the first). */
async function openStructure(page: Page, scenario: Scenario, tab = "Roles") {
  await page.goto(`/${scenario.slug}/teamos/`);
  const item = page
    .getByRole("link", { name: "Org structure", exact: true })
    .and(page.locator(`[href="/${scenario.slug}/teamos/structure/"]`));
  await item.click();
  await expect(page).toHaveURL(new RegExp(`/${scenario.slug}/teamos/structure/?$`));
  await expect(item).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("heading", { level: 1, name: "Org structure" })).toBeVisible();
  if (tab !== "Roles") await page.getByRole("tab", { name: tab }).click();
  return page.getByRole("region", { name: tab });
}

/** The first column of a part's table, row by row. */
const firstColumn = (part: ReturnType<Page["getByRole"]>) => part.locator("tbody tr > :first-child");

/**
 * Each person reads the company's roles as reporting lines, each role in a box under the role it reports
 * to, with who holds it. Only those who may edit the org chart have the other parts (levels, departments,
 * permissions, logs) as tabs and the buttons to change them; the others have the Roles part alone, are
 * told why, and an address of another part opens Roles.
 */
for (const key of KEYS) {
  test(`Org structure, as ${key}`, async ({ scenario, signedIn }) => {
    test.skip(!scenario.company.people.some((p) => p.key === key), `${scenario.company.id} has no ${key}`);
    const person = scenario.person(key);
    const page = await signedIn(key);

    const roles = await openStructure(page, scenario);
    const lines = roles.getByRole("list", { name: "Reporting lines" });
    const companyRoles = scenario.company.roles as (Named & { reports_to?: string })[];
    await Promise.all(companyRoles.map((role) => expect(lines).toContainText(role.name)));
    // A role that reports to another sits in that role's branch, under its box.
    const reporting = companyRoles.find((role) => role.reports_to);
    if (reporting) {
      const branch = lines.locator("li").filter({ hasText: reporting.reports_to! }).first();
      await expect(branch.locator(":scope > ul")).toContainText(reporting.name);
    }
    await expect(roles.getByText("Each box is a role, under the role it reports to.")).toBeVisible();

    if (!mayEdit(person)) {
      await expect(page.getByText(refusalFor(person))).toBeVisible();
      await expect(page.getByRole("tablist")).toHaveCount(0);
      await expect(page.getByRole("button", { name: "Add a role" })).toHaveCount(0);
      await page.goto(`/${scenario.slug}/teamos/structure/?part=logs`);
      await expect(page.getByRole("region", { name: "Roles" })).toBeVisible();
      await expect(page.getByRole("region", { name: "Logs" })).toHaveCount(0);
      return;
    }
    await expect(page.getByText("You may not edit the org chart")).toHaveCount(0);
    await expect(page.getByRole("tab")).toHaveText(["Roles", "Levels", "Departments", "Permissions", "Logs"]);
    await expect(page.getByRole("tab", { name: "Roles" })).toHaveAttribute("aria-selected", "true");

    await page.getByRole("tab", { name: "Levels" }).click();
    const levels = page.getByRole("region", { name: "Levels" });
    const ladder = (scenario.company.levels as Named[]).toSorted((a, b) => (a.rank ?? 0) - (b.rank ?? 0));
    await expect(firstColumn(levels)).toHaveText(ladder.map((level) => level.name));
    await expect(page.getByRole("button", { name: "Add a level" })).toBeVisible();

    await page.getByRole("tab", { name: "Departments" }).click();
    const departments = page.getByRole("region", { name: "Departments" });
    const names = (scenario.company.departments as Named[]).map((d) => d.name);
    await expect(firstColumn(departments)).toHaveText(names.toSorted((a, b) => a.localeCompare(b)));
  });
}

/**
 * Someone who may edit the chart (the company's HR officer, else its admin) adds a level, a department
 * and a role, changes a permission, is refused with the reason when a level still has a role on it, and
 * retires all three again.
 */
test("Org structure, changed by an editor", async ({ scenario, signedIn }) => {
  const editor =
    scenario.people.find((p) => mayEdit(p) && p.plane_role !== "admin") ?? scenario.people.find((p) => mayEdit(p));
  if (!editor) throw new Error(`${scenario.company.id} has nobody who may edit the org chart.`);
  const page = await signedIn(editor.key);
  // A retry runs in the same workspace, so the names differ each time.
  const tag = Date.now().toString(36);
  const level = `Trainee ${tag}`;
  const department = `Projects ${tag}`;
  const role = `Project Lead ${tag}`;

  const levels = await openStructure(page, scenario, "Levels");
  await page.getByRole("button", { name: "Add a level" }).click();
  await page.getByLabel("Level name").fill(level);
  await page.getByRole("button", { name: "Add the level" }).click();
  await expect(firstColumn(levels).last()).toHaveText(level);

  // Logs: the change is the newest of the chart's, made by the editor, under the name Plane shows for
  // them (their display name; the scenario's users have their email's first part, as Plane's sign-up gives).
  await page.getByRole("tab", { name: "Logs" }).click();
  const newest = page.getByRole("region", { name: "Logs" }).locator("tbody tr").first();
  await expect(newest).toContainText(`Added the level "${level}"`);
  await expect(newest.getByRole("cell").nth(1)).toHaveText(editor.email.split("@")[0]);

  await page.getByRole("tab", { name: "Departments" }).click();
  const departments = page.getByRole("region", { name: "Departments" });
  await page.getByRole("button", { name: "Add a department" }).click();
  await page.getByLabel("Department name").fill(department);
  await page.getByRole("button", { name: "Add the department" }).click();
  await expect(departments.getByRole("row", { name: new RegExp(department) })).toBeVisible();

  await page.getByRole("tab", { name: "Roles" }).click();
  const roles = page.getByRole("region", { name: "Roles" });
  // The list is where a role is edited and retired; the view stays when the tab changes.
  await roles.getByRole("button", { name: "List" }).click();
  await page.getByRole("button", { name: "Add a role" }).click();
  const dialog = page.getByRole("dialog", { name: "Add a role" });
  await dialog.getByLabel("Role (job title)").fill(role);
  await dialog.getByRole("combobox", { name: "Department" }).click();
  await page.getByRole("option", { name: department, exact: true }).click();
  // The new level is the bottom one, which the form chooses first.
  await expect(dialog.getByRole("combobox", { name: "Level" })).toHaveText(level);
  await dialog.getByRole("button", { name: "Add the role" }).click();
  await expect(dialog).toHaveCount(0);
  const row = roles.getByRole("row", { name: new RegExp(role) });
  // The first role of a department leads it.
  await expect(row).toContainText("Lead role");
  await expect(row).toContainText("Vacant");
  // As reporting lines, a vacant role's box is dashed.
  await roles.getByRole("button", { name: "Reporting lines" }).click();
  const box = roles
    .getByRole("list", { name: "Reporting lines" })
    .locator("div.border-dashed")
    .filter({ hasText: role });
  await expect(box).toContainText("Vacant");
  await roles.getByRole("button", { name: "List" }).click();

  // A level that still has a role is not retired, and the page says why.
  await page.getByRole("tab", { name: "Levels" }).click();
  await page.getByRole("button", { name: `Retire the level ${level}` }).click();
  // In Plane's toast; Plane also copies it to a live region for screen readers.
  await expect(
    page
      .getByRole("region", { name: "Notifications" })
      .getByText(`1 role is still on this level ("${role}"): move them to another level first.`)
  ).toBeVisible();
  await expect(firstColumn(levels).last()).toHaveText(level);

  await page.getByRole("tab", { name: "Permissions" }).click();
  const permissions = page.getByRole("region", { name: "Permissions" });
  await permissions.getByRole("combobox", { name: `Create projects: ${role}` }).click();
  await page.getByRole("option", { name: "No", exact: true }).click();
  const cellOf = permissions
    .getByRole("row", { name: new RegExp(role) })
    .getByRole("cell")
    .nth(1);
  await expect(cellOf).toContainText("No · role");

  await page.getByRole("tab", { name: "Roles" }).click();
  await page.getByRole("button", { name: `Retire the role ${role}` }).click();
  await expect(row).toHaveCount(0);
  await page.getByRole("tab", { name: "Departments" }).click();
  await page.getByRole("button", { name: `Retire the department ${department}` }).click();
  await expect(departments.getByRole("row", { name: new RegExp(department) })).toHaveCount(0);
  await page.getByRole("tab", { name: "Levels" }).click();
  await page.getByRole("button", { name: `Retire the level ${level}` }).click();
  await expect(firstColumn(levels)).not.toContainText([level]);
});
