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
      return { status: answer.status, body: (text ? JSON.parse(text) : {}) as Record<string, unknown> };
    },
    { how: method, where: path, what: body }
  );
}

const toast = (page: Page, text: string) => page.getByRole("region", { name: "Notifications" }).getByText(text).first();

type Board = { id: string; name: string; widgets?: { title: string; width: number }[] };

/**
 * Dashboards made of widgets (apps/api/plane/teamos/dashboards.py, widgets.py; apps/web/teamos/app/dashboards/).
 * An admin makes a project of their own with three work items, one overdue, then, from Plane's sidebar, a
 * dashboard on that project, picked first, shared with the workspace, and two Number widgets: all its work items (3) and the
 * overdue ones (1). They arrange them (the second first, the other half the width), and the layout is kept. A member
 * who is in another project, not that one, opens the shared dashboard: the same widgets count nothing for them, and
 * say why, and they cannot change it. The owner removes a widget and deletes the dashboard; both projects are archived at the end.
 */
test("Dashboards: made, shared and arranged, each viewer counting only what they may see", async ({
  scenario,
  signedIn,
}) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.find((p) => p.plane_role === "member");
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member.`);
  const code = `D${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const name = `Ops ${code}`;
  const all = `All of ${code}`;
  const late = `Overdue in ${code}`;
  const base = `/api/teamos/workspaces/${scenario.slug}/dashboards/`;
  const page = await signedIn(root.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const other = await signedIn(member.key);
  await other.goto(`/${scenario.slug}/teamos/`);
  let projectId = "";
  let sideId = "";

  try {
    // A project only the admin is in, with three work items, one past its due date.
    const project = await call(page, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Dash ${code}`,
      identifier: code,
      network: 0,
    });
    expect(project.status).toBe(201);
    projectId = project.body.id as string;
    const items = `/api/workspaces/${scenario.slug}/projects/${projectId}/issues/`;
    const made = await Promise.all([
      call(page, "POST", items, { name: `Inspect ${code}` }),
      call(page, "POST", items, { name: `Report ${code}` }),
      call(page, "POST", items, { name: `Late ${code}`, target_date: "2020-01-01" }),
    ]);
    expect(made.map((m) => m.status)).toEqual([201, 201, 201]);
    // The member is in a project of their own, not in that one.
    const side = await call(page, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Side ${code}`,
      identifier: `S${code.slice(1)}`,
      network: 0,
    });
    expect(side.status).toBe(201);
    sideId = side.body.id as string;
    const memberId = (await call(other, "GET", "/api/users/me/")).body.id as string;
    const joined = await call(page, "POST", `/api/workspaces/${scenario.slug}/projects/${sideId}/members/`, {
      members: [{ member_id: memberId, role: 15 }],
    });
    expect(joined.status).toBe(201);

    // From Plane's sidebar: a new dashboard, shared with the workspace.
    await page
      .getByRole("link", { name: "Dashboards", exact: true })
      .and(page.locator(`[href="/${scenario.slug}/teamos/dashboards/"]`))
      .click();
    await expect(page.getByRole("heading", { level: 1, name: "Dashboards" })).toBeVisible();
    await page.getByRole("button", { name: "New dashboard" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("combobox", { name: "Project" }).click();
    await page.getByRole("option", { name: `Dash ${code} (${code})` }).click();
    await dialog.getByRole("textbox", { name: "Name" }).fill(name);
    await dialog.getByRole("radio", { name: "Everyone in the workspace" }).click();
    await dialog.getByRole("button", { name: "Make the dashboard" }).click();
    await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
    await expect(page.getByText("No widgets yet: add one with Add a widget.")).toBeVisible();

    // Two Number widgets, counting the dashboard's project: all its work items, and the overdue ones.
    const widgets = page.getByRole("list", { name: "Widgets" });
    const addWidget = async (title: string, overdue: boolean, count: number) => {
      await page.getByRole("button", { name: "Add a widget" }).click();
      await dialog.getByRole("textbox", { name: "Title" }).fill(title);
      if (overdue) await dialog.getByRole("checkbox", { name: "Overdue only" }).click();
      await dialog.getByRole("button", { name: "Add the widget" }).click();
      await expect(toast(page, `Added "${title}"`)).toBeVisible();
      await expect(widgets.getByRole("listitem", { name: title }).getByLabel(`${title}: ${count}`)).toBeVisible();
    };
    await addWidget(all, false, 3);
    await addWidget(late, true, 1);

    // Arranged: the overdue one first, the other half the width; the layout is kept.
    await page.getByRole("button", { name: "Arrange" }).click();
    await page.getByRole("button", { name: `Move ${late} earlier` }).click();
    await widgets.getByRole("listitem", { name: all }).getByRole("combobox", { name: "Width" }).click();
    await page.getByRole("option", { name: "A half" }).click();
    await page.getByRole("button", { name: "Save the layout" }).click();
    await expect(toast(page, "Saved the layout")).toBeVisible();
    await page.reload();
    await expect(widgets.getByRole("listitem").first()).toHaveAttribute("aria-label", late);
    const id = page.url().split("/dashboards/")[1].replace(/\/$/, "");
    const kept = (await call(page, "GET", `${base}${id}/`)).body.dashboard as Board;
    expect(kept.widgets?.map((w) => [w.title, w.width])).toEqual([
      [late, 3],
      [all, 6],
    ]);

    // A member who is not in the project: the same dashboard counts nothing for them, and says why.
    await other.goto(`/${scenario.slug}/teamos/dashboards/`);
    await other
      .getByRole("region", { name: "Shared with the workspace" })
      .getByRole("link", { name, exact: true })
      .click();
    await expect(other.getByRole("heading", { level: 1, name })).toBeVisible();
    const theirs = other.getByRole("list", { name: "Widgets" }).getByRole("listitem", { name: all });
    await expect(theirs.getByLabel(`${all}: 0`)).toBeVisible();
    await expect(
      theirs.getByText("The dashboard's project is not one of yours, so its work items are not counted here.")
    ).toBeVisible();
    await expect(other.getByRole("button", { name: "Add a widget" })).toHaveCount(0);
    await expect(other.getByRole("button", { name: `Remove ${all}` })).toHaveCount(0);

    // The owner removes a widget, then deletes the dashboard.
    await page.getByRole("button", { name: `Remove ${late}` }).click();
    await dialog.getByRole("button", { name: "Remove the widget" }).click();
    await expect(toast(page, `Removed "${late}".`)).toBeVisible();
    await expect(widgets.getByRole("listitem")).toHaveCount(1);
    await page.getByRole("button", { name: "Delete the dashboard" }).click();
    await dialog.getByRole("button", { name: "Delete the dashboard" }).click();
    await expect(toast(page, `Deleted the dashboard "${name}".`)).toBeVisible();
    await expect(page.getByRole("heading", { level: 1, name: "Dashboards" })).toBeVisible();
    await expect(page.getByRole("link", { name, exact: true })).toHaveCount(0);
  } finally {
    const left = ((await call(page, "GET", base)).body.dashboards as Board[]).filter((d) => d.name === name);
    await Promise.all(left.map((d) => call(page, "DELETE", `${base}${d.id}/`)));
    const archived = await Promise.all(
      [projectId, sideId]
        .filter(Boolean)
        .map((id) => call(page, "POST", `/api/workspaces/${scenario.slug}/projects/${id}/archive/`))
    );
    expect(archived.every((a) => a.status < 300)).toBe(true);
  }
});
