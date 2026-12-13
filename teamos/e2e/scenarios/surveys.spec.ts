import { execFile } from "node:child_process";
import { join } from "node:path";
import { promisify } from "node:util";
import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

type Answer = { status: number; body: Record<string, unknown> };

/** A call to Plane's or our API as the signed-in person: the status and the answer. */
async function call(page: Page, method: string, where: string, body?: object): Promise<Answer> {
  return page.evaluate(
    async ({ how, url, what }) => {
      const init: RequestInit = { method: how, credentials: "include" };
      if (what) {
        init.headers = { "Content-Type": "application/json" };
        init.body = JSON.stringify(what);
      }
      const answer = await fetch(url, init);
      return {
        status: answer.status,
        body: ((await answer.json().catch(() => null)) ?? {}) as Record<string, unknown>,
      };
    },
    { how: method, url: where, what: body }
  );
}

const run = promisify(execFile);
const SCRIPT = join(import.meta.dirname, "..", "..", "tools", "survey.sh");

/** teamos/tools/survey.sh with a person's API key in its environment: what it printed, or why it stopped. */
async function surveySh(baseURL: string, slug: string, key: string, ...args: string[]): Promise<string> {
  try {
    const { stdout } = await run("bash", [SCRIPT, ...args], {
      env: { ...process.env, TEAMOS_URL: baseURL, TEAMOS_WORKSPACE: slug, TEAMOS_API_KEY: key },
    });
    return stdout.trim();
  } catch (failure) {
    return String((failure as { stderr?: string }).stderr ?? failure).trim();
  }
}

/**
 * Survey jobs (apps/api/plane/teamos/surveys.py): off until an admin of the workspace turns them on for a project
 * in Admin › Set up. A survey job is refused a priority with the reason, also in Plane's own sidebar. A member of
 * the project clocks in on a job from its properties in Plane's work item page, and submits it; with their API key,
 * teamos/tools/survey.sh picks, shows and releases another, and its refusal says why. Then the admin makes the
 * Survey KPI as an ordinary dashboard: a Number of the jobs completed against the week before, added in the editor,
 * and a Table by surveyor with the measures, its columns renamed. Turned off and deleted again at the end.
 * The API key stays in the test's memory and the script's environment: nothing prints it.
 */
test("Survey jobs: turned on, picked, submitted and released, with their refusals", async ({
  scenario,
  signedIn,
  baseURL,
}) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.findLast((p) => p.plane_role === "member");
  if (!root || !member || !baseURL) throw new Error(`${scenario.company.id} needs an admin and a member.`);
  const code = `S${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  const plane = `/api/workspaces/${scenario.slug}`;
  const surveys = `/api/teamos/workspaces/${scenario.slug}/surveys`;
  let projectId = "";
  let tokenId = "";
  let boardId = "";
  const boards = `/api/teamos/workspaces/${scenario.slug}/dashboards/`;
  const surveyor = await signedIn(member.key);

  try {
    const made = await call(admin, "POST", `${plane}/projects/`, {
      name: `Surveys ${code}`,
      identifier: code,
      network: 2,
    });
    expect(made.status).toBe(201);
    projectId = made.body.id as string;
    await surveyor.goto(`/${scenario.slug}/teamos/`);
    const them = (await call(surveyor, "GET", "/api/users/me/")).body as {
      id: string;
      first_name: string;
      last_name?: string;
    };
    const joined = await call(admin, "POST", `${plane}/projects/${projectId}/members/`, {
      members: [{ member_id: them.id, role: 15 }],
    });
    expect(joined.status).toBe(201);
    const jobs = `${plane}/projects/${projectId}/issues/`;
    expect((await call(admin, "POST", jobs, { name: `Before ${code}`, priority: "high" })).status).toBe(201);

    // Turned on in Admin › Set up.
    await admin.goto(`/${scenario.slug}/teamos/admin/`);
    const section = admin.getByRole("region", { name: "Survey jobs" });
    await expect(section.getByText(/^Off\. Turned on for a project/)).toBeVisible();
    await section.getByRole("combobox", { name: "Turn survey jobs on for" }).click();
    await admin.getByRole("option", { name: `Surveys ${code} (${code})`, exact: true }).click();
    await section.getByRole("button", { name: "Turn survey jobs on" }).click();
    await expect(admin.getByText(`Survey jobs are on, in the Surveys ${code} project (${code}).`)).toBeVisible();
    await expect(section.getByText(`On, in the Surveys ${code} project (${code})`, { exact: false })).toBeVisible();
    // Plane starts a new project's work items in Backlog; survey jobs are picked from Todo.
    await expect(
      section.getByText(
        `New work items of the Surveys ${code} project start in Backlog, and a job is picked once it is in Todo: make Todo the project's default state, in its settings under States, for new jobs to be ready for survey at once.`
      )
    ).toBeVisible();
    const listed = (await call(admin, "GET", `${plane}/projects/${projectId}/states/`)).body as unknown;
    const states = (Array.isArray(listed) ? listed : Object.values(listed as object).flat()) as {
      id: string;
      group: string;
    }[];
    const todo = states.find((state) => state.group === "unstarted");
    if (!todo) throw new Error("A new Plane project has a Todo state.");
    expect((await call(admin, "POST", `${plane}/projects/${projectId}/states/${todo.id}/mark-default/`)).status).toBe(
      204
    );

    // No priority.
    const refused = await call(admin, "POST", jobs, { name: `Quay ${code}`, priority: "urgent" });
    expect(refused).toEqual({
      status: 400,
      body: expect.objectContaining({
        error_code: "SURVEY_NO_PRIORITY",
        error: `Work item not created: survey jobs of the Surveys ${code} project (${code}) have no priority, and this one was given Urgent. Set Priority to None and save again.`,
      }),
    });
    const quay = await call(admin, "POST", jobs, { name: `Quay ${code}` });
    expect(quay.status).toBe(201);
    const kept = await call(admin, "PATCH", `${jobs}${String(quay.body.id)}/`, { priority: "low" });
    expect(kept.status).toBe(400);
    expect(kept.body.error).toBe(
      `Priority not changed: survey jobs of the Surveys ${code} project (${code}) have no priority, so it stays None (asked for: Low).`
    );

    // Clocked in and submitted from the work item's page.
    await surveyor.goto(`/${scenario.slug}/browse/${code}-2/`);
    await expect(surveyor.getByText(`Quay ${code}`).first()).toBeVisible();
    await expect(surveyor.getByText("Nobody yet")).toBeVisible();
    await expect(surveyor.getByText("No visits yet")).toBeVisible();
    await surveyor.getByRole("button", { name: "Clock in", exact: true }).click();
    await expect(surveyor.getByText(`Clocked in on ${code}-2: visit 1, In Progress.`)).toBeVisible();
    await expect(surveyor.getByText(/^Clocked in since .+ \(visit 1\)$/)).toBeVisible();
    const visits = surveyor.getByRole("list", { name: "Visits" });
    await expect(visits.getByText(`Visit 1 · ${them.first_name}`, { exact: false })).toBeVisible();
    await surveyor.getByRole("button", { name: "Submit", exact: true }).click();
    await expect(surveyor.getByText(`Submitted ${code}-2: Done; visit 1 lasted 0h 00m.`)).toBeVisible();
    await expect(surveyor.getByText("0h 00m in 1 visit")).toBeVisible();
    await expect(surveyor.getByRole("button", { name: "Clock in", exact: true })).toHaveCount(0);
    // Plane's own Priority on the page is refused, and the toast gives the reason.
    await surveyor.getByRole("button", { name: "Priority, None" }).first().click();
    await surveyor.getByRole("option", { name: "Urgent" }).click();
    await expect(
      surveyor
        .getByText(
          `Priority not changed: survey jobs of the Surveys ${code} project (${code}) have no priority, so it stays None (asked for: Urgent).`
        )
        .first()
    ).toBeVisible();
    const shown = (await call(surveyor, "GET", `${surveys}/jobs/${code}-2/`)).body as {
      state: { group: string };
      visits: { ended_how: string }[];
    };
    expect(shown.state.group).toBe("completed");
    expect(shown.visits.map((v) => v.ended_how)).toEqual(["submitted"]);

    // With an API key, from a terminal.
    const token = await call(surveyor, "POST", "/api/users/api-tokens/", { label: `survey.sh ${code}` });
    expect(token.status).toBe(201);
    tokenId = token.body.id as string;
    const key = token.body.token as string;
    expect(await surveySh(baseURL, scenario.slug, key, "pick", `${code}-1`)).toBe(
      `survey.sh: pick ${code}-1: HTTP 409: ${code}-1 is Backlog, not ready for survey: move it to Todo first.`
    );
    expect(await surveySh(baseURL, scenario.slug, key, "pick", `${code}-2`)).toBe(
      `survey.sh: pick ${code}-2: HTTP 409: ${code}-2 is Done, so it cannot be picked.`
    );
    expect((await call(admin, "POST", jobs, { name: `Pier ${code}` })).status).toBe(201);
    expect(await surveySh(baseURL, scenario.slug, key, "pick", `${code}-3`)).toBe(
      `Clocked in on ${code}-3: visit 1, In Progress.`
    );
    const show = await surveySh(baseURL, scenario.slug, key, "show", `${code}-3`);
    expect(show).toContain(`${code}-3  Pier ${code}`);
    expect(show).toContain(`state: In Progress   surveyor: ${them.first_name}`);
    expect(show).toMatch(/visit 1 {2}.+ {2}in \d{4}-\d\d-\d\d \d\d:\d\d {2}out - {2}open/);
    expect(await surveySh(baseURL, scenario.slug, key, "release", `${code}-3`)).toMatch(
      new RegExp(`^Released ${code}-3: back to Todo; .+ unassigned\\.$`)
    );

    // The Survey KPI is an ordinary dashboard: widgets with measures, pointed at the survey project.
    const board = await call(admin, "POST", boards, { name: `Survey KPI ${code}` });
    expect(board.status).toBe(201);
    boardId = (board.body as { dashboard: { id: string } }).dashboard.id;
    await admin.goto(`/${scenario.slug}/teamos/dashboards/${boardId}/`);
    await admin.getByRole("button", { name: "Add a widget" }).click();
    const editor = admin.getByRole("dialog");
    await editor.getByRole("textbox", { name: "Title" }).fill("Surveys completed");
    await editor.getByRole("combobox", { name: "Measure" }).click();
    await admin.getByRole("option", { name: "Completed", exact: true }).click();
    await editor.getByRole("checkbox", { name: "Compare with the period before" }).click();
    await editor.getByRole("combobox", { name: "Period" }).click();
    await admin.getByRole("option", { name: "Last 7 days" }).click();
    await editor.getByRole("checkbox", { name: `Surveys ${code} (${code})` }).click();
    await editor.getByRole("button", { name: "Add the widget" }).click();
    const widgets = admin.getByRole("list", { name: "Widgets" });
    const completed = widgets.getByRole("listitem", { name: "Surveys completed" });
    await expect(completed.getByLabel("Surveys completed: 1")).toBeVisible();
    await expect(completed.getByText("▲ 1 more than the period before")).toBeVisible();
    // A table by surveyor whose columns read in the company's words.
    const table = await call(admin, "POST", `${boards}${boardId}/widgets/`, {
      kind: "table",
      title: "By surveyor",
      config: {
        projects: [projectId],
        period: "7d",
        rows: "assignee",
        columns: "measures",
        labels: { completed: "Surveys", total_time: "Time on survey" },
      },
    });
    expect(table.status).toBe(201);
    await admin.reload();
    const bySurveyor = widgets.getByRole("listitem", { name: "By surveyor" });
    await expect(bySurveyor.getByRole("columnheader")).toHaveText([
      "Assignee",
      "Surveys",
      "Average time in progress",
      "Time on survey",
    ]);
    const surveyorName = [them.first_name, them.last_name].filter(Boolean).join(" ");
    await expect(bySurveyor.getByRole("row", { name: surveyorName }).getByRole("cell").first()).toHaveText("1");
    await bySurveyor.getByRole("button", { name: "Edit By surveyor" }).click();
    await expect(editor.getByRole("textbox", { name: "Completed" })).toHaveValue("Surveys");
    await expect(editor.getByRole("textbox", { name: "Total time in progress" })).toHaveValue("Time on survey");
    await editor.getByRole("button", { name: "Cancel" }).click();
  } finally {
    if (boardId) await call(admin, "DELETE", `${boards}${boardId}/`);
    if (tokenId) await call(surveyor, "DELETE", `/api/users/api-tokens/${tokenId}/`);
    await call(admin, "PUT", `${surveys}/setup/`, { project_id: null });
    if (projectId) await call(admin, "POST", `${plane}/projects/${projectId}/archive/`);
  }
});
