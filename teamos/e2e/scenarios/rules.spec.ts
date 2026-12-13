import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

/** A call to Plane's or our API as the signed-in person: the status and the answer. */
async function call(page: Page, method: string, path: string, body?: object) {
  return page.evaluate(
    async ({ method: how, path: where, body: what }) => {
      const init: RequestInit = { method: how, credentials: "include" };
      if (what) {
        init.headers = { "Content-Type": "application/json" };
        init.body = JSON.stringify(what);
      }
      const answer = await fetch(where, init);
      return { status: answer.status, body: (await answer.json().catch(() => ({}))) as Record<string, unknown> };
    },
    { method, path, body }
  );
}

type State = { id: string; group: string };
type Row = { id: string; name: string; origin: string; start_date: string | null };

/**
 * The task rules (apps/api/plane/teamos/task_rules.py) in the real stack: a change made through Plane's own API
 * reaches our reactions through Plane's worker. An admin picks a new Tasks project and makes two task types, the
 * second following the first; a member makes a task of the first, starts it in Plane (it gets today as its start
 * date) and completes it (the task that follows is made). Then the admin runs the rules from the Admin page,
 * which the member sees only if they may manage the company set-up; the Tasks page has no such button.
 * The types are retired, and the project archived, at the end.
 */
test("The task rules react to Plane's own changes, and run on demand", async ({ scenario, signedIn }) => {
  // It opens Plane's own pages several times: with the whole suite running, that takes about a minute.
  test.slow();
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.find(
    (p) => p.plane_role === "member" && p.role && p.expect.may["Create tickets"]?.[0] === "yes"
  );
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member who may create tickets.`);
  const api = `/api/teamos/workspaces/${scenario.slug}`;
  const code = `R${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  const cleanup: string[] = [];
  let projectId = "";

  try {
    const project = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Rules ${code}`,
      identifier: code,
      network: 2,
    });
    expect(project.status).toBe(201);
    projectId = project.body.id as string;
    expect((await call(admin, "PUT", `${api}/tasks/project/`, { project_id: projectId })).status).toBe(200);

    const listing = await call(admin, "GET", `${api}/task-types/`);
    const department = (listing.body.options as { departments: { id: string }[] }).departments[0];
    const follow = await call(admin, "POST", `${api}/task-types/`, {
      name: `Follow ${code}`,
      default_department_id: department.id,
    });
    expect(follow.status).toBe(201);
    cleanup.unshift(`${api}/task-types/${String(follow.body.id)}/`);
    const check = await call(admin, "POST", `${api}/task-types/`, {
      name: `Check ${code}`,
      default_department_id: department.id,
      transitions: [{ to_type_id: follow.body.id, trigger: "completed" }],
    });
    expect(check.status).toBe(201);
    cleanup.unshift(`${api}/task-types/${String(check.body.id)}/`);

    const page = await signedIn(member.key);
    await page.goto(`/${scenario.slug}/teamos/`);
    const me = (await call(page, "GET", "/api/users/me/")).body.id as string;
    const meta = (await call(page, "GET", `${api}/tasks/meta/`)).body;
    const states = meta.states as State[];
    const created = await call(page, "POST", `${api}/tasks/`, {
      name: `Look at it ${code}`,
      type_id: check.body.id,
      owner_user_id: me,
    });
    expect(created.status).toBe(201);
    const taskId = (created.body.task as { id: string }).id;
    const plane = `/api/workspaces/${scenario.slug}/projects/${projectId}/issues/${taskId}/`;
    const stateOf = (group: string) => states.find((s) => s.group === group)!.id;

    // Started in Plane: the start date is today's.
    expect((await call(page, "PATCH", plane, { state_id: stateOf("started") })).status).toBeLessThan(300);
    await expect
      .poll(async () => ((await call(page, "GET", `${api}/tasks/${taskId}/`)).body.task as Row).start_date, {
        timeout: 30_000,
      })
      .toBe(meta.today as string);

    // Completed in Plane: the task that follows is made, in its type's department (the admin sees every one).
    expect((await call(page, "PATCH", plane, { state_id: stateOf("completed") })).status).toBeLessThan(300);
    await expect
      .poll(
        async () =>
          ((await call(admin, "GET", `${api}/tasks/?view=all&type=${String(follow.body.id)}`)).body.tasks as Row[]).map(
            (row) => `${row.name} (${row.origin})`
          ),
        { timeout: 30_000 }
      )
      .toEqual([`Follow ${code} (chain)`]);

    // Run from the Admin page, by whoever may manage the company set-up.
    await admin.goto(`/${scenario.slug}/teamos/admin/`);
    await admin.getByRole("button", { name: "Run the rules now" }).click();
    await expect(
      admin.getByRole("region", { name: "Notifications" }).getByText("Ran the rules.").first()
    ).toBeVisible();
    await expect(admin.getByText(/^Ran the rules at /)).toBeVisible();
    await page.goto(`/${scenario.slug}/teamos/tasks/`);
    await expect(page.getByRole("heading", { level: 1, name: "Tasks" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Run the rules now" })).toHaveCount(0);
    if (member.expect.may["Manage the company set-up"]?.[0] !== "yes") {
      await page.goto(`/${scenario.slug}/teamos/admin/`);
      await expect(page.getByText(/uses the Admin page\.$/)).toBeVisible();
      await expect(page.getByRole("button", { name: "Run the rules now" })).toHaveCount(0);
    }
  } finally {
    // One after another: the type that leads to the other first; then the project.
    await cleanup.reduce(
      (before, path) => before.then(async () => expect((await call(admin, "DELETE", path)).status).toBe(200)),
      Promise.resolve()
    );
    if (projectId)
      expect(
        (await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/archive/`)).status
      ).toBeLessThan(300);
  }
});
