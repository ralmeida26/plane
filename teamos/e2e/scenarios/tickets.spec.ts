import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

type Answer = { status: number; body: Record<string, unknown> & { error?: string } };
type Found = { key: string; name: string };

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
 * Ticket search, saved filters and bulk reassign (apps/api/plane/teamos/tickets.py): an admin picks a new Tasks
 * project and gives a member two tickets; the member finds them, and themself in the org chart, from one search,
 * and keeps a saved filter; the admin moves both tickets back to the queue with a handover note, which is a
 * comment in Plane's own work item page. The project is archived at the end.
 */
test("Tickets are searched, filters saved, and a person's tickets moved at once", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.find((p) => p.plane_role === "member" && p.role);
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member with a role.`);
  const api = `/api/teamos/workspaces/${scenario.slug}`;
  const code = `K${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  let projectId = "";

  try {
    const project = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Tickets ${code}`,
      identifier: code,
      network: 2,
    });
    expect(project.status).toBe(201);
    projectId = project.body.id as string;
    expect((await call(admin, "PUT", `${api}/tasks/project/`, { project_id: projectId })).status).toBe(200);

    const page = await signedIn(member.key);
    await page.goto(`/${scenario.slug}/teamos/`);
    const me = (await call(page, "GET", "/api/users/me/")).body.id as string;
    const keys = await ["Call the garage", "Check the invoice"].reduce(
      (before, name) =>
        before.then(async (made) => {
          const answer = await call(admin, "POST", `${api}/tasks/`, {
            name: `${name} ${code}`,
            owner_user_id: me,
            confirm: true,
          });
          expect(answer.status).toBe(201);
          return [...made, (answer.body.task as Found).key];
        }),
      Promise.resolve([] as string[])
    );

    // One search box: a ticket by its key or by words of its name, and the person in the org chart.
    const byKey = await call(page, "GET", `${api}/search/?q=${keys[1].toLowerCase()}`);
    expect((byKey.body.tasks as Found[])[0].key).toBe(keys[1]);
    const byWords = await call(page, "GET", `${api}/search/?q=${encodeURIComponent(`garage ${code}`)}`);
    expect((byWords.body.tasks as Found[]).map((t) => t.key)).toEqual([keys[0]]);
    const people = await call(page, "GET", `${api}/search/?q=${encodeURIComponent(member.first_name)}`);
    expect((people.body.people as { user_id: string }[]).map((p) => p.user_id)).toContain(me);

    // A saved filter of one's own, one name each.
    const saved = await call(page, "POST", `${api}/filters/`, {
      name: `Late ${code}`,
      filter: { view: "mine", overdue: "1" },
      pinned: true,
    });
    expect(saved.status).toBe(201);
    const again = await call(page, "POST", `${api}/filters/`, { name: `late ${code}` });
    expect(again).toEqual({
      status: 409,
      body: expect.objectContaining({ error: `You already have a saved filter called "late ${code}".` }),
    });
    const mine = await call(page, "GET", `${api}/filters/`);
    expect((mine.body.filters as { name: string }[]).map((f) => f.name)).toContain(`Late ${code}`);
    expect((await call(admin, "GET", `${api}/filters/`)).body.filters).not.toContainEqual(
      expect.objectContaining({ name: `Late ${code}` })
    );
    const filterId = (saved.body.filter as { id: string }).id;
    expect((await call(page, "DELETE", `${api}/filters/${filterId}/`)).status).toBe(200);

    // Every open ticket of the member back to the queue, with a handover note.
    const body = { from_user_id: me, to_user_id: null, handover_note: `Away for a while ${code}` };
    const preview = await call(admin, "POST", `${api}/tasks/bulk-reassign/`, { ...body, dry_run: true });
    expect(preview.status).toBe(200);
    expect(preview.body.moved).toBe(0);
    expect((preview.body.tasks as Found[]).map((t) => t.key).toSorted()).toEqual(keys.toSorted());
    const moved = await call(admin, "POST", `${api}/tasks/bulk-reassign/`, body);
    expect(moved.body).toMatchObject({ moved: 2, to_name: null, skipped: [] });

    await page.goto(`/${scenario.slug}/browse/${keys[0]}/`);
    await expect(page.getByText(`Away for a while ${code}`)).toBeVisible();
    const issue = await call(page, "GET", `/api/workspaces/${scenario.slug}/work-items/${keys[0]}/`);
    expect(issue.body.assignee_ids).toEqual([]);
  } finally {
    if (projectId)
      expect(
        (await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/archive/`)).status
      ).toBeLessThan(300);
  }
});
