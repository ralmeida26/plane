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

type Row = { id: string; title: string; read_at: string | null };

/**
 * The TeamOS inbox (apps/api/plane/teamos/notify.py, task_notices.py; apps/web/teamos/app/notifications/page.tsx).
 * An admin picks a new Tasks project and gives a member a work item with Plane's own API; the inbox reaction tells
 * the member, through Plane's worker. The member sees it on the TeamOS home and on the Notifications page (from
 * Plane's sidebar), marks it as read, and switches "Due tomorrow" off and email on. Their preferences are put back,
 * and the project archived, at the end.
 */
test("The inbox: told of a task, read, and the preferences", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.findLast((p) => p.plane_role === "member" && p.role);
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member in the chart.`);
  const code = `N${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const base = `/api/teamos/workspaces/${scenario.slug}`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  const page = await signedIn(member.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  let projectId = "";

  try {
    const project = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Inbox ${code}`,
      identifier: code,
      network: 2,
    });
    expect(project.status).toBe(201);
    projectId = project.body.id as string;
    expect((await call(admin, "PUT", `${base}/tasks/project/`, { project_id: projectId })).status).toBe(200);

    const me = (await call(page, "GET", "/api/users/me/")).body.id as string;
    const given = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/issues/`, {
      name: `Check the meter ${code}`,
      assignee_ids: [me],
    });
    expect(given.status).toBe(201);
    const title = `${code}-1: Check the meter ${code} is assigned to you`;
    await expect
      .poll(
        async () =>
          ((await call(page, "GET", `${base}/notifications/?unread=1`)).body.notifications as Row[]).some(
            (row) => row.title === title
          ),
        { timeout: 30_000 }
      )
      .toBe(true);

    // The TeamOS home shows the newest; Plane's sidebar leads to all of them.
    await page.goto(`/${scenario.slug}/teamos/`);
    await expect(page.getByRole("region", { name: "Your notifications" }).getByText(title)).toBeVisible();
    const item = page
      .getByRole("link", { name: /^Notifications/ })
      .and(page.locator(`[href="/${scenario.slug}/teamos/notifications/"]`));
    await expect(item.getByLabel(/unread$/)).toBeVisible();
    await item.click();
    await expect(page.getByRole("heading", { level: 1, name: "Notifications" })).toBeVisible();
    const row = page.getByRole("region", { name: "Inbox" }).getByRole("listitem", { name: title });
    await expect(row.getByRole("link", { name: title })).toHaveAttribute("href", `/${scenario.slug}/browse/${code}-1/`);
    await expect(row.getByText("Assigned to me")).toBeVisible();
    await row.getByRole("button", { name: "Mark as read" }).click();
    await expect(row.getByRole("button", { name: "Mark as read" })).toHaveCount(0);
    const rows = (await call(page, "GET", `${base}/notifications/`)).body.notifications as Row[];
    expect(rows.find((r) => r.title === title)?.read_at).not.toBeNull();

    // How they are told: "Due tomorrow" off, and email, which is not sent yet.
    const prefs = page.getByRole("region", { name: "How you are told" });
    await prefs.getByRole("switch", { name: "Due tomorrow" }).click();
    await expect(prefs.getByRole("switch", { name: "Due tomorrow" })).not.toBeChecked();
    await prefs.getByRole("radio", { name: "Email" }).click();
    await expect(prefs.getByRole("radio", { name: "Email" })).toBeChecked();
    await expect(prefs.getByText("Email is not sent yet", { exact: false })).toBeVisible();
    await page.reload();
    await expect(prefs.getByRole("switch", { name: "Due tomorrow" })).not.toBeChecked();
    const saved = (await call(page, "GET", `${base}/notifications/prefs/`)).body;
    expect([saved.channel, saved.muted]).toEqual(["email", ["due_tomorrow"]]);
  } finally {
    expect((await call(page, "PATCH", `${base}/notifications/prefs/`, { channel: "in_app", muted: [] })).status).toBe(
      200
    );
    if (projectId)
      expect(
        (await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/archive/`)).status
      ).toBeLessThan(300);
  }
});
