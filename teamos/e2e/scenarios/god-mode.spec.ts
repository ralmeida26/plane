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
