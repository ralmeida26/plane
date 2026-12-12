/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { expect, test } from "../fixtures";

/** The TeamOS settings in God mode: there for the instance admin, and not for anybody else. */
test("God mode has a TeamOS entry and page, as the instance admin", async ({ signedIn }) => {
  const page = await signedIn("admin", "god-mode");
  await page.goto("/god-mode/general/");
  const entry = page.getByRole("navigation", { name: "Instance settings" }).getByRole("link", { name: "TeamOS" });
  await expect(entry).toBeVisible();
  await entry.click();
  await expect(page).toHaveURL(/\/god-mode\/teamos\/?$/);
  await expect(entry).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("heading", { name: "TeamOS" })).toBeVisible();
  await expect(page.getByText("Settings of TeamOS for this installation.").first()).toBeVisible();
  await expect(page).toHaveTitle("TeamOS Settings - God Mode");
});

test("God mode does not open for someone who is not the instance admin", async ({ scenario, signedIn }) => {
  const member = scenario.people.find((p) => p.plane_role === "member");
  test.skip(!member, "no member");
  const page = await signedIn(member!.key);
  await page.goto("/god-mode/teamos/");
  // God mode sends them to its sign-in page, as it does on any of its own pages.
  await expect(page.getByText("Manage your Plane instance")).toBeVisible();
  await expect(page.getByText("Settings of TeamOS for this installation.")).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Instance settings" })).toHaveCount(0);
});

const LIMIT_REACHED =
  /This installation is limited to one workspace and it already has \d+\. Another workspace cannot be created\./;

/**
 * Workspaces are created in God mode only, and the installation holds one: the scenarios' workspaces are
 * already more than that, so God mode offers no "Create workspace" and says why, and its create page shows
 * the reason instead of the form. A member of a workspace is refused a workspace of their own with the
 * reason, and the web app offers none. Only the claims company plays it, since the limit is the
 * installation's and the companies' scenarios run side by side.
 */
test("Workspaces are created in God mode only, so many per installation", async ({ scenario, signedIn }) => {
  test.skip(scenario.company.id !== "claims", "the limit belongs to the whole installation: one company plays it");
  const god = await signedIn("admin", "god-mode");
  await god.goto("/god-mode/workspace/");
  await expect(god.getByRole("status").filter({ hasText: LIMIT_REACHED })).toBeVisible();
  await expect(god.getByRole("button", { name: "Create workspace" })).toHaveCount(0);
  await god.goto("/god-mode/workspace/create/");
  await expect(god.getByRole("status").filter({ hasText: LIMIT_REACHED })).toBeVisible();
  await expect(god.getByLabel("Name your workspace")).toHaveCount(0);
  await expect(god.getByRole("button", { name: "Create workspace" })).toHaveCount(0);

  const member = scenario.people.find((p) => p.plane_role === "member");
  if (!member) throw new Error(`${scenario.company.id} has no member.`);
  const page = await signedIn(member.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const refused = await page.evaluate(async () => {
    const answer = await fetch("/api/workspaces/", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "Elsewhere", slug: `elsewhere-${Date.now().toString(36)}` }),
    });
    return { status: answer.status, body: await answer.json() };
  });
  expect(refused).toEqual({
    status: 403,
    body: {
      error:
        "Workspaces are created by the instance admin in God mode. To work in an existing one, ask the instance admin for an invitation.",
    },
  });
  await page.goto("/create-workspace/");
  await expect(page.getByText("Only your instance admin can create workspaces")).toBeVisible();
});
