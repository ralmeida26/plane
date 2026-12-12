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
      return { status: answer.status, body: (await answer.json().catch(() => null)) as Record<string, unknown> };
    },
    { method, path, body }
  );
}

/** Plane's toast (Plane also copies it to a live region for screen readers, hence the first). */
const toast = (page: Page, text: string) => page.getByRole("region", { name: "Notifications" }).getByText(text).first();

/**
 * The org chart's "Create projects: No" and "Create tickets: No", and a template's required field, refused in
 * Plane's own forms and views with the reason (apps/api/plane/teamos/create_rules.py).
 */
test("Plane's create forms refuse what the org chart or a template does not allow, with the reason", async ({
  scenario,
  signedIn,
}) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.find((p) => p.plane_role === "member" && p.role);
  if (!root || !member?.role) throw new Error(`${scenario.company.id} needs an admin and a member with a role.`);
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);

  // A template with a required field, the project's default.
  const code = `R${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const project = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
    name: `Rules ${code}`,
    identifier: code,
    network: 2,
  });
  expect(project.status).toBe(201);
  const projectId = project.body.id as string;
  expect(
    (
      await call(admin, "POST", `/api/teamos/workspaces/${scenario.slug}/projects/${projectId}/templates/`, {
        name: "Workshop survey",
        is_default: true,
        fields: [{ label: "Workshop name", type: "text", required: true }],
      })
    ).status
  ).toBe(201);
  await admin.goto(`/${scenario.slug}/projects/${projectId}/issues/`);
  await admin.getByRole("button", { name: "Add work item" }).first().click();
  const dialog = admin.getByRole("dialog", { name: "Create new work item" });
  await expect(dialog.getByText("Fields marked * are required.")).toBeVisible();
  await dialog.getByPlaceholder("Title").fill("A survey");
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    toast(
      admin,
      `Work item not created: the Rules ${code} template "Workshop survey" requires "Workshop name". Fill it in the ` +
        "create form."
    )
  ).toBeVisible();
  // The toast covers Save: Enter in the field submits Plane's form.
  await dialog.getByRole("textbox", { name: "Workshop name *" }).fill("Harbour Motors");
  await dialog.getByRole("textbox", { name: "Workshop name *" }).press("Enter");
  await expect(dialog).toBeHidden();

  // The member's role may not create projects or tickets (they are in the project, so Plane would let them).
  const page = await signedIn(member.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const me = await call(page, "GET", "/api/users/me/");
  const joined = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/members/`, {
    members: [{ member_id: me.body.id, role: 15 }],
  });
  expect(joined.status).toBe(201);
  const structure = await call(admin, "GET", `/api/teamos/workspaces/${scenario.slug}/structure/`);
  const role = (structure.body.roles as { id: string; name: string }[]).find((r) => r.name === member.role);
  if (!role) throw new Error(`No role "${member.role}" on the chart.`);
  const roleUrl = `/api/teamos/workspaces/${scenario.slug}/structure/roles/${role.id}/`;
  expect((await call(admin, "PATCH", roleUrl, { can_create_projects: false, can_create_tickets: false })).status).toBe(
    200
  );
  try {
    await page.goto(`/${scenario.slug}/projects/`);
    await page.getByRole("button", { name: "Add Project", exact: true }).click();
    await page.getByRole("textbox", { name: "Project name" }).fill(`Blocked ${code}`);
    await page.getByRole("button", { name: "Create project" }).click();
    await expect(
      toast(page, `Project not created: you may not create projects: your role, ${role.name}, does not allow it.`)
    ).toBeVisible();
    const refused = await call(page, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/issues/`, {
      name: "Not allowed",
    });
    expect(refused.status).toBe(403);
    expect(refused.body.error).toBe(
      `Work item not created: you may not create tickets: your role, ${role.name}, does not allow it.`
    );
  } finally {
    await call(admin, "PATCH", roleUrl, { can_create_projects: null, can_create_tickets: null });
  }
});
