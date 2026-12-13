import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

type Answer = { status: number; body: Record<string, unknown> & { error?: string } };
type Task = {
  id: string;
  key: string;
  name: string;
  state: { group: string };
  owner: { user_id: string } | null;
  type: { name: string } | null;
  is_parent: boolean;
  origin: string;
};

/** A call to Plane's or our API as the signed-in person: the status and the answer. */
async function call(page: Page, method: string, path: string, body?: object): Promise<Answer> {
  return page.evaluate(
    async ({ method: how, path: where, body: what }) => {
      const init: RequestInit = { method: how, credentials: "include" };
      if (what) {
        init.headers = { "Content-Type": "application/json" };
        init.body = JSON.stringify(what);
      }
      const answer = await fetch(where, init);
      return { status: answer.status, body: (await answer.json().catch(() => ({}))) as Answer["body"] };
    },
    { method, path, body }
  );
}

/**
 * The company's Tasks project (apps/api/plane/teamos/tasks_project.py, work_tasks.py): an admin picks a new
 * project, a member makes a task of a type for themself and fills in an intake, and both are Plane work items
 * of that project, with the type's label and the values in Plane's own work item page. What the scenario made
 * is retired, and its project archived, at the end.
 */
test("Tasks and intakes are work items of the project the company picked", async ({ scenario, signedIn }) => {
  // It opens Plane's own pages several times: with the whole suite running, that takes about a minute.
  test.slow();
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.find(
    (p) => p.plane_role === "member" && p.role && p.expect.may["Create tickets"]?.[0] === "yes"
  );
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member who may create tickets.`);
  const api = `/api/teamos/workspaces/${scenario.slug}`;
  const code = `T${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  const cleanup: string[] = [];
  let projectId = "";

  try {
    const project = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Tasks ${code}`,
      identifier: code,
      network: 2,
    });
    expect(project.status).toBe(201);
    projectId = project.body.id as string;
    const picked = await call(admin, "PUT", `${api}/tasks/project/`, { project_id: projectId });
    expect(picked.status).toBe(200);
    expect(picked.body.project).toMatchObject({ name: `Tasks ${code}`, missing: [] });

    const listing = await call(admin, "GET", `${api}/task-types/`);
    const department = (listing.body.options as { departments: { id: string }[] }).departments[0];
    const made = await call(admin, "POST", `${api}/task-types/`, {
      name: `Check ${code}`,
      default_department_id: department.id,
      turnaround_days: 2,
      fields: [{ label: `Ref ${code}`, type: "text" }],
    });
    expect(made.status).toBe(201);
    const typeId = made.body.id as string;
    const fieldKey = (made.body.fields as { key: string }[])[0].key;
    cleanup.unshift(`${api}/task-types/${typeId}/`);

    const page = await signedIn(member.key);
    await page.goto(`/${scenario.slug}/teamos/`);
    const me = (await call(page, "GET", "/api/users/me/")).body.id as string;
    const created = await call(page, "POST", `${api}/tasks/`, {
      name: `Call the customer ${code}`,
      type_id: typeId,
      owner_user_id: me,
      values: { [fieldKey]: "A-1" },
    });
    expect(created.status).toBe(201);
    const task = created.body.task as Task;
    expect(task).toMatchObject({
      key: `${code}-1`,
      state: { group: "unstarted" },
      owner: { user_id: me },
      type: { name: `Check ${code}` },
      origin: "person",
    });

    // In Plane's own pages: the work item, its label, and the type's field in its sidebar.
    await page.goto(`/${scenario.slug}/projects/${projectId}/issues/`);
    await expect(page.getByText(`Call the customer ${code}`)).toBeVisible();
    await page.goto(`/${scenario.slug}/browse/${task.key}/`);
    await expect(page.getByText(`Check ${code}`).first()).toBeVisible();
    await expect(page.getByRole("textbox", { name: `Ref ${code}` })).toHaveValue("A-1");

    const template = await call(admin, "POST", `${api}/intake-templates/`, {
      name: `Request ${code}`,
      title_pattern: "Request {number}",
      fields: [{ label: "Number", required: true }],
      first_type_ids: [typeId],
    });
    expect(template.status).toBe(201);
    cleanup.unshift(`${api}/intake-templates/${String(template.body.id)}/`);
    const empty = await call(page, "POST", `${api}/intake-templates/${String(template.body.id)}/submit/`, {
      values: {},
    });
    expect(empty).toEqual({
      status: 400,
      body: expect.objectContaining({ error: 'Intake not submitted: fill in "Number".' }),
    });
    const intake = await call(page, "POST", `${api}/intake-templates/${String(template.body.id)}/submit/`, {
      values: { number: "42" },
    });
    expect(intake.status).toBe(201);
    expect(intake.body.parent).toMatchObject({ name: "Request 42", is_parent: true, origin: "intake" });
    expect((intake.body.tasks as Task[]).map((t) => t.name)).toEqual([`Check ${code}: Request 42`]);
    await page.goto(`/${scenario.slug}/projects/${projectId}/issues/`);
    await expect(page.getByText(`Check ${code}: Request 42`)).toBeVisible();
  } finally {
    // One after another: the intake template before the type it starts; then the project.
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
