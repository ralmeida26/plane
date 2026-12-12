/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test as base, type Page } from "@playwright/test";

/** What the TeamOS home shows a person: "yes" or "no" for each permission, and where it comes from. */
export type Expected = {
  plane_role: string;
  chart: string;
  may: Record<string, ["yes" | "no", string]>;
  sees: string;
  assigns: string;
};

export type CompanyPerson = {
  key: string;
  first_name: string;
  last_name?: string;
  plane_role: "admin" | "member" | "guest";
  role?: string;
  instance_admin?: boolean;
  expect: Expected;
};

/** A company setup in companies/: its org chart, and the people the scenarios play. */
export type Company = {
  id: string;
  name: string;
  about: string;
  levels: object[];
  departments: object[];
  roles: object[];
  people: CompanyPerson[];
};

export type ScenarioPerson = CompanyPerson & { email: string };

export type Scenario = {
  company: Company;
  slug: string;
  people: ScenarioPerson[];
  person: (key: string) => ScenarioPerson;
};

type Sessions = Record<string, { app: string; admin: string | null }>;

export type ScenarioOptions = { companyFile: string };

/** Where the api container is (stack.sh's Compose project names it teamos-e2e-api-1). */
const API_CONTAINER = process.env.TEAMOS_E2E_API ?? "teamos-e2e-api-1";

/**
 * Runs manage.py teamos_scenario setup in the api container with the scenario's document on standard
 * input. The answer holds session keys, so it is read here and never printed.
 */
function setUp(document: object): { slug: string; sessions: Sessions } {
  const run = spawnSync("docker", ["exec", "-i", API_CONTAINER, "python", "manage.py", "teamos_scenario", "setup"], {
    input: JSON.stringify(document),
    encoding: "utf8",
    maxBuffer: 10 * 1024 * 1024,
  });
  if (run.error) throw new Error(`docker could not be run for the scenario setup: ${run.error.message}`);
  if (run.status !== 0) {
    const said = run.stderr.trim().split("\n").findLast(Boolean) ?? `exit status ${run.status}`;
    throw new Error(`The scenario could not be set up in ${API_CONTAINER}: ${said}`);
  }
  const line = run.stdout
    .trim()
    .split("\n")
    .findLast((text) => text.startsWith("{"));
  if (!line) throw new Error("manage.py teamos_scenario setup gave no answer.");
  const answer = JSON.parse(line) as { workspace: { slug: string }; sessions: Sessions };
  return { slug: answer.workspace.slug, sessions: answer.sessions };
}

export const test = base.extend<
  { signedIn: (key: string, where?: "app" | "god-mode") => Promise<Page> },
  ScenarioOptions & { scenario: Scenario; sessions: Sessions }
>({
  companyFile: ["companies/claims.json", { option: true, scope: "worker" }],

  // Each worker of each project makes its own workspace and people, with a run id in the slug and the
  // addresses, so runs never meet. They stay behind: the installation is thrown away (stack.sh down).
  scenario: [
    async ({ companyFile }, use) => {
      const company = JSON.parse(readFileSync(join(import.meta.dirname, companyFile), "utf8")) as Company;
      const run = `${Date.now().toString(36)}${randomBytes(2).toString("hex")}`;
      const people = company.people.map((person) => ({
        ...person,
        email: `${person.key}-${run}@e2e.teamos.invalid`,
      }));
      const { slug, sessions } = setUp({
        slug: `e2e-${company.id}-${run}`,
        name: `${company.name} (e2e ${run})`,
        company: { levels: company.levels, departments: company.departments, roles: company.roles },
        people: people.map(({ expect: _expect, ...person }) => person),
      });
      sessionsByWorker.set(slug, sessions);
      const person = (key: string) => {
        const found = people.find((p) => p.key === key);
        if (!found) throw new Error(`${company.id} has no person "${key}".`);
        return found;
      };
      await use({ company, slug, people, person });
    },
    { scope: "worker" },
  ],

  sessions: [async ({ scenario }, use) => use(sessionsByWorker.get(scenario.slug) ?? {}), { scope: "worker" }],

  // A browser signed in as one of the scenario's people: in the web app, or in God mode. Plane's own
  // sign-in leaves the same cookie; the session is made by the setup.
  signedIn: async ({ browser, baseURL, sessions }, use) => {
    const contexts: Awaited<ReturnType<typeof browser.newContext>>[] = [];
    await use(async (key, where = "app") => {
      const session = where === "god-mode" ? sessions[key]?.admin : sessions[key]?.app;
      if (!session) throw new Error(`"${key}" has no ${where} session: only an instance admin signs in to God mode.`);
      const context = await browser.newContext({ baseURL });
      contexts.push(context);
      await context.addCookies([
        {
          name: where === "god-mode" ? "admin-session-id" : "session-id",
          value: session,
          url: baseURL,
          httpOnly: true,
          sameSite: "Lax",
        },
      ]);
      return context.newPage();
    });
    await Promise.all(contexts.map((context) => context.close()));
  },
});

/** The session keys of each worker's scenario, kept out of the scenario object that tests may log. */
const sessionsByWorker = new Map<string, Sessions>();

export { expect } from "@playwright/test";
