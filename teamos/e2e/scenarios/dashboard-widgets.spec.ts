import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

/** A call to Plane's or our API as the signed-in person: the status and the answer. */
async function call(page: Page, method: string, path: string, body?: object) {
  return page.evaluate(
    async ({ how, where, what }) => {
      const init: RequestInit = { method: how, credentials: "include" };
      if (what) {
        init.headers = { "Content-Type": "application/json" };
        init.body = JSON.stringify(what);
      }
      const answer = await fetch(where, init);
      const text = await answer.text();
      return { status: answer.status, body: (text ? JSON.parse(text) : {}) as unknown };
    },
    { how: method, where: path, what: body }
  );
}

const toast = (page: Page, text: string) => page.getByRole("region", { name: "Notifications" }).getByText(text).first();

type Board = { id: string; name: string; widgets: { kind: string; title: string }[] };
type Listed = { dashboards: Board[]; templates: { id: string; name: string }[] };

/** A person's name as TeamOS shows it (field_values.person_name): first and last name. */
const nameOf = (p: { first_name: string; last_name?: string }) => [p.first_name, p.last_name].filter(Boolean).join(" ");

/**
 * Widget kinds and templates (apps/api/plane/teamos/widgets.py, dashboard_templates.py;
 * apps/web/teamos/components/dashboards/widget-views.tsx). An admin makes a project with a member and three work
 * items: one assigned to themself, one assigned to the member and overdue, one done and unassigned. They start a
 * dashboard from the "Work overview" template (test-plane's old Dashboard): its eleven widgets are there. They add,
 * from the editor, a Bar chart by assignee split by state, and, through the API, a Table, a Work item list, a
 * Leaderboard and a Line chart on that project, and read each one's figures on the page. They share it; the member
 * makes a copy of it, which is theirs and counts the same project for them. Both dashboards are deleted and the
 * project archived at the end.
 */
test("Dashboard widgets: the kinds, a template and a copy", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.find((p) => p.plane_role === "member");
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member.`);
  const code = `W${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const name = `Overview ${code}`;
  const project = `Wid ${code}`;
  const base = `/api/teamos/workspaces/${scenario.slug}/dashboards/`;
  const page = await signedIn(root.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const other = await signedIn(member.key);
  await other.goto(`/${scenario.slug}/teamos/`);
  let projectId = "";

  try {
    const me = ((await call(page, "GET", "/api/users/me/")).body as { id: string }).id;
    const them = ((await call(other, "GET", "/api/users/me/")).body as { id: string }).id;
    const made = await call(page, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: project,
      identifier: code,
      network: 0,
    });
    expect(made.status).toBe(201);
    projectId = (made.body as { id: string }).id;
    const plane = `/api/workspaces/${scenario.slug}/projects/${projectId}`;
    const joined = await call(page, "POST", `${plane}/members/`, { members: [{ member_id: them, role: 15 }] });
    expect(joined.status).toBe(201);
    const states = (await call(page, "GET", `${plane}/states/`)).body as { id: string; group: string }[];
    const done = states.find((s) => s.group === "completed")?.id;
    const items = await Promise.all([
      call(page, "POST", `${plane}/issues/`, { name: `Inspect ${code}`, priority: "high", assignee_ids: [me] }),
      call(page, "POST", `${plane}/issues/`, { name: `Late ${code}`, target_date: "2020-01-01", assignee_ids: [them] }),
      call(page, "POST", `${plane}/issues/`, { name: `Report ${code}`, state_id: done }),
    ]);
    expect(items.map((m) => m.status)).toEqual([201, 201, 201]);

    // A dashboard on the new project, picked first, started from the "Work overview" template.
    await page.goto(`/${scenario.slug}/teamos/dashboards/`);
    await page.getByRole("button", { name: "New dashboard" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("combobox", { name: "Project" }).click();
    await page.getByRole("option", { name: `${project} (${code})` }).click();
    await dialog.getByRole("combobox", { name: "Start from" }).click();
    await page.getByRole("option", { name: 'The template "Work overview"' }).click();
    await expect(dialog.getByRole("textbox", { name: "Name" })).toHaveValue("Work overview");
    await dialog.getByRole("textbox", { name: "Name" }).fill(name);
    await dialog.getByRole("radio", { name: "Everyone in the workspace" }).click();
    await dialog.getByRole("button", { name: "Make the dashboard" }).click();
    await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
    await expect(page.getByText(`Counts ${project} (${code})`)).toBeVisible();
    const widgets = page.getByRole("list", { name: "Widgets" });
    await expect(widgets.getByRole("listitem")).toHaveCount(11);
    const byState = widgets.getByRole("listitem", { name: "Work items by state" });
    await byState.getByRole("button", { name: "Show the figures" }).click();
    await expect(byState.getByRole("table", { name: "Work items by state: the figures" }).getByRole("row")).toHaveCount(
      6
    );
    await expect(
      widgets.getByRole("listitem", { name: "By project" }).getByRole("row", { name: project })
    ).toBeVisible();
    const id = page.url().split("/dashboards/")[1].replace(/\/$/, "");

    // From the editor: a Bar chart by assignee, split by state, counting the dashboard's project.
    await page.getByRole("button", { name: "Add a widget" }).click();
    await dialog.getByRole("combobox", { name: "Kind" }).click();
    await page.getByRole("option", { name: "Bar chart" }).click();
    await dialog.getByRole("textbox", { name: "Title" }).fill(`Workload ${code}`);
    await dialog.getByRole("combobox", { name: "Count by" }).click();
    await page.getByRole("option", { name: "Assignee" }).click();
    await dialog.getByRole("checkbox", { name: "Split each bar by state" }).click();
    await dialog.getByRole("button", { name: "Add the widget" }).click();
    await expect(toast(page, `Added "Workload ${code}"`)).toBeVisible();
    const workload = widgets.getByRole("listitem", { name: `Workload ${code}` });
    await workload.getByRole("button", { name: "Show the figures" }).click();
    // Each row: the assignee, Backlog, Todo, In progress, Done, Cancelled, and all their work items.
    const figures = workload.getByRole("table", { name: `Workload ${code}: the figures` });
    const counts = (who: string) => figures.getByRole("row", { name: who }).getByRole("cell");
    await expect(counts(nameOf(root))).toHaveText([nameOf(root), "1", "0", "0", "0", "0", "1"]);
    await expect(counts(nameOf(member))).toHaveText([nameOf(member), "1", "0", "0", "0", "0", "1"]);
    await expect(counts("Unassigned")).toHaveText(["Unassigned", "0", "0", "0", "1", "0", "1"]);

    // The other kinds, added through the API, count the same project.
    const add = async (kind: string, title: string, config: object) => {
      const answer = await call(page, "POST", `${base}${id}/widgets/`, { kind, title, config });
      expect(answer.status).toBe(201);
    };
    await add("table", `Table ${code}`, { rows: "project" });
    await add("list", `List ${code}`, { sort: "due" });
    await add("leaderboard", `Leaders ${code}`, { order: "most" });
    await add("line", `Flow ${code}`, { series: "flow", period: "7d" });
    await page.reload();
    // Total, Pending, In progress, Completed, Cancelled, Overdue.
    const row = (where: Page, title: string) =>
      where
        .getByRole("list", { name: "Widgets" })
        .getByRole("listitem", { name: title })
        .getByRole("row", { name: project })
        .getByRole("cell");
    await expect(row(page, `Table ${code}`)).toHaveText(["3", "2", "0", "1", "0", "1"]);
    const list = widgets.getByRole("listitem", { name: `List ${code}` }).getByRole("list", { name: `List ${code}` });
    await expect(list.getByRole("listitem").first()).toContainText(`Late ${code}`);
    await expect(list.getByRole("listitem").first()).toContainText("Overdue, due");
    await expect(list.getByRole("listitem")).toHaveCount(3);
    const leaders = widgets.getByRole("listitem", { name: `Leaders ${code}` });
    await expect(leaders.getByRole("listitem", { name: `${nameOf(root)}: 1` })).toBeVisible();
    await expect(leaders.getByRole("listitem", { name: `${nameOf(member)}: 1` })).toBeVisible();
    await expect(leaders.getByText("among 2 members of its projects")).toBeVisible();
    const flow = widgets.getByRole("listitem", { name: `Flow ${code}` });
    await flow.getByRole("button", { name: "Show the figures" }).click();
    const today = flow
      .getByRole("table", { name: `Flow ${code}: the figures` })
      .getByRole("row")
      .last();
    await expect(today).toContainText("(so far)");
    await expect(today.getByRole("cell").nth(1)).toHaveText("3");
    await expect(today.getByRole("cell").nth(2)).toHaveText("1");

    // The member makes a copy of the shared dashboard: theirs, counting the project they are in.
    await other.goto(`/${scenario.slug}/teamos/dashboards/${id}/`);
    await expect(other.getByRole("heading", { level: 1, name })).toBeVisible();
    await other.getByRole("button", { name: "Make a copy" }).click();
    const theirDialog = other.getByRole("dialog");
    await expect(theirDialog.getByRole("textbox", { name: "Name" })).toHaveValue(`Copy of ${name}`);
    await expect(theirDialog.getByRole("combobox", { name: "Project" })).toContainText(`${project} (${code})`);
    await theirDialog.getByRole("button", { name: "Make the dashboard" }).click();
    await expect(toast(other, `Made the dashboard "Copy of ${name}"`)).toBeVisible();
    await expect(other.getByRole("heading", { level: 1, name: `Copy of ${name}` })).toBeVisible();
    await expect(other.getByText("Yours. Only you see it.")).toBeVisible();
    const theirs = other.getByRole("list", { name: "Widgets" });
    await expect(theirs.getByRole("listitem")).toHaveCount(16);
    await expect(row(other, `Table ${code}`)).toHaveText(["3", "2", "0", "1", "0", "1"]);
    await expect(other.getByRole("button", { name: "Add a widget" })).toBeVisible();
  } finally {
    const cleaned = async (who: Page, title: string) => {
      const listed = (await call(who, "GET", base)).body as Listed;
      const left = listed.dashboards.filter((d) => d.name === title);
      await Promise.all(left.map((d) => call(who, "DELETE", `${base}${d.id}/`)));
    };
    await Promise.all([cleaned(other, `Copy of ${name}`), cleaned(page, name)]);
    if (projectId)
      expect(
        (await call(page, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/archive/`)).status
      ).toBeLessThan(300);
  }
});
