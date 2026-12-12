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

/** Plane's toast (Plane also copies it to a live region for screen readers, hence the first). */
const toast = (page: Page, text: string | RegExp) =>
  page.getByRole("region", { name: "Notifications" }).getByText(text).first();

/**
 * The Tasks page (apps/web/teamos/app/tasks/page.tsx): an admin picks a new Tasks project; a member opens Tasks
 * from Plane's sidebar, makes a task for themself, comments on it, puts it back in the queue, takes it again from
 * the department queue, and saves a filter and deletes it. The project is archived at the end.
 */
test("The Tasks page: make, comment, queue, take and filter", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.find(
    (p) => p.plane_role === "member" && p.role && p.expect.may["Create tickets"]?.[0] === "yes"
  );
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member who may create tickets.`);
  const code = `P${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  let projectId = "";

  try {
    const project = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Board ${code}`,
      identifier: code,
      network: 2,
    });
    expect(project.status).toBe(201);
    projectId = project.body.id as string;
    const picked = await call(admin, "PUT", `/api/teamos/workspaces/${scenario.slug}/tasks/project/`, {
      project_id: projectId,
    });
    expect(picked.status).toBe(200);

    const page = await signedIn(member.key);
    await page.goto(`/${scenario.slug}/teamos/`);
    const item = page
      .getByRole("link", { name: "Tasks", exact: true })
      .and(page.locator(`[href="/${scenario.slug}/teamos/tasks/"]`));
    await item.click();
    await expect(page.getByRole("heading", { level: 1, name: "Tasks" })).toBeVisible();
    await expect(item).toHaveAttribute("aria-current", "page");

    // A new task, owned by its maker by default.
    await page.getByRole("button", { name: "New task" }).click();
    const create = page.getByRole("dialog", { name: "New task" });
    await create.getByLabel(/^Name\s*\*?$/).fill(`Fix the door ${code}`);
    await create.getByRole("button", { name: "Create task" }).click();
    const key = `${code}-1`;
    await expect(toast(page, `Made ${key}.`)).toBeVisible();
    const list = page.getByRole("region", { name: "Tasks" });
    await expect(list.getByRole("button", { name: `${key} Fix the door ${code}` })).toBeVisible();

    // Its panel: a comment, then back to the department's queue.
    await list.getByRole("button", { name: `${key} Fix the door ${code}` }).click();
    const panel = page.getByRole("dialog", { name: `${key} Fix the door ${code}` });
    await panel.getByLabel("Add a comment").fill(`On my way ${code}`);
    await panel.getByRole("button", { name: "Add comment" }).click();
    await expect(toast(page, "Comment added.")).toBeVisible();
    await expect(panel.getByText(`On my way ${code}`)).toBeVisible();
    await expect(panel.getByRole("link", { name: "Open in Plane" })).toHaveAttribute(
      "href",
      `/${scenario.slug}/browse/${key}/`
    );
    await panel.getByRole("button", { name: "Back to the queue" }).click();
    const queue = page.getByRole("dialog", { name: `Put ${key} back in the queue` });
    await queue.getByRole("button", { name: "Put back in the queue" }).click();
    await expect(toast(page, new RegExp(`^${key} is back in the .+ queue\\.$`))).toBeVisible();
    await expect(panel.getByText(/^Nobody: in the .+ queue$/)).toBeVisible();
    await panel.getByRole("button", { name: "Close" }).last().click();

    // The department queue: anyone of the department takes it.
    await page.getByRole("tab", { name: "Department queue" }).click();
    await list.getByRole("button", { name: `Take ${key}` }).click();
    await expect(toast(page, `You own ${key}.`)).toBeVisible();
    await expect(list.getByRole("button", { name: `Take ${key}` })).toHaveCount(0);

    // A saved filter of one's own.
    await page.getByLabel("Find", { exact: true }).fill(code);
    await expect(page).toHaveURL(new RegExp(`[?&]q=${code}`));
    await page.getByRole("button", { name: "Save this filter" }).click();
    const save = page.getByRole("dialog", { name: "Save this filter" });
    await save.getByLabel(/^Name\s*\*?$/).fill(`Door ${code}`);
    await save.getByRole("button", { name: "Save" }).click();
    await expect(toast(page, `Saved the filter "Door ${code}".`)).toBeVisible();
    const saved = page.getByRole("region", { name: "Saved filters" });
    await expect(saved.getByRole("button", { name: `Door ${code}`, exact: true })).toBeVisible();
    await saved.getByRole("button", { name: `Delete the saved filter Door ${code}` }).click();
    await expect(saved.getByRole("button", { name: `Door ${code}`, exact: true })).toHaveCount(0);
  } finally {
    if (projectId)
      expect(
        (await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/archive/`)).status
      ).toBeLessThan(300);
  }
});
