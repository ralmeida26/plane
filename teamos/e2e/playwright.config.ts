/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { defineConfig, devices } from "@playwright/test";
import type { ScenarioOptions } from "./fixtures";

/** The installation under test (stack.sh starts one on this address). */
const url = process.env.TEAMOS_E2E_URL ?? "http://localhost:8180";

/**
 * One project per company setup in companies/: every scenario runs once for each, in a workspace and with
 * people of its own (fixtures.ts).
 */
export default defineConfig<ScenarioOptions>({
  testDir: "scenarios",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : [["list"]],
  use: {
    baseURL: url,
    // A trace holds the scenario people's session cookies: keys of a throw-away installation (README.md).
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    ...devices["Desktop Chrome"],
  },
  projects: [
    { name: "claims", use: { companyFile: "companies/claims.json" } },
    { name: "it-desk", use: { companyFile: "companies/it-desk.json" } },
  ],
});
