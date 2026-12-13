import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

type Answer = { status: number; body: Record<string, unknown> };

/** A call to Plane's or our API as the signed-in person: the status and the answer. */
async function call(page: Page, method: string, path: string, body?: object): Promise<Answer> {
  return page.evaluate(
    async ({ how, where, what }) => {
      const init: RequestInit = { method: how, credentials: "include" };
      if (what) {
        init.headers = { "Content-Type": "application/json" };
        init.body = JSON.stringify(what);
      }
      const answer = await fetch(where, init);
      return {
        status: answer.status,
        body: ((await answer.json().catch(() => null)) ?? {}) as Record<string, unknown>,
      };
    },
    { how: method, where: path, what: body }
  );
}

/**
 * A delivery as another system sends it: no session cookie, the hook's secret in the Authorization header. The
 * secret stays in this test's memory: no assertion compares or prints it.
 */
async function deliver(page: Page, hookId: string, secret: string, body: object): Promise<Answer> {
  return page.evaluate(
    async ({ where, what, key }) => {
      const answer = await fetch(where, {
        method: "POST",
        credentials: "omit",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${key}` },
        body: JSON.stringify(what),
      });
      return {
        status: answer.status,
        body: ((await answer.json().catch(() => null)) ?? {}) as Record<string, unknown>,
      };
    },
    { where: `/api/teamos/hooks/${hookId}/`, what: body, key: secret }
  );
}

type Field = { key: string; text: string };
type Hook = { id: string; url: string; secret_hint: string };
type Made = { created: boolean; work_item: { id: string; key: string; name: string; url: string } };

/**
 * Inbound webhooks (apps/api/plane/teamos/intake_hooks.py), through the proxy as a sender reaches them. An admin
 * makes a project whose default template has a required text field and a choice, with a member, and adds a hook
 * whose mapping reads a monitoring tool's alert. Without a session, with the secret: the alert makes a work item
 * (201) authored by the System user, with its name, priority, assignee and fields; the same alert id again updates
 * it (200); an alert with no workshop is refused with the template's rule. A new secret stops the old one; a paused
 * hook refuses (409); a removed one is gone (404). The project is archived at the end.
 */
test("Inbound webhooks: another system's JSON makes and updates work items", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.findLast((p) => p.plane_role === "member");
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member.`);
  const code = `H${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  let projectId = "";

  try {
    const made = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Hooks ${code}`,
      identifier: code,
      network: 2,
    });
    expect(made.status).toBe(201);
    projectId = made.body.id as string;
    const plane = `/api/workspaces/${scenario.slug}/projects/${projectId}`;
    const other = await signedIn(member.key);
    await other.goto(`/${scenario.slug}/teamos/`);
    const them = (await call(other, "GET", "/api/users/me/")).body as { id: string };
    expect(
      (await call(admin, "POST", `${plane}/members/`, { members: [{ member_id: them.id, role: 15 }] })).status
    ).toBe(201);
    const template = await call(
      admin,
      "POST",
      `/api/teamos/workspaces/${scenario.slug}/projects/${projectId}/templates/`,
      {
        name: "Alert",
        is_default: true,
        fields: [
          { label: `Workshop ${code}`, type: "text", required: true },
          { label: `Cover ${code}`, type: "choice", options: ["Motor", "Property"] },
        ],
      }
    );
    expect(template.status).toBe(201);
    const [workshop, cover] = (template.body.fields as Field[]).map((f) => f.key);

    // The hook, with its mapping; its secret comes this once.
    const hooks = `/api/teamos/workspaces/${scenario.slug}/projects/${projectId}/hooks/`;
    const added = await call(admin, "POST", hooks, {
      name: "Monitoring",
      about: "Alerts from the monitoring tool",
      mapping: {
        name: "{alert.title}",
        description: "{alert.message}",
        priority: "{alert.severity}",
        assignees: "{alert.owner}",
        external_id: "{alert.id}",
        fields: { [workshop]: "{alert.place.workshop}", [cover]: "{alert.tags.0}" },
      },
    });
    expect(added.status).toBe(201);
    const hook = added.body.hook as Hook;
    const secret = added.body.secret as string;
    expect(hook.url.endsWith(`/api/teamos/hooks/${hook.id}/`)).toBe(true);
    expect((await call(admin, "GET", hooks)).body.hooks).toHaveLength(1);

    const alert = {
      alert: {
        id: `A-${code}`,
        title: `Disk full ${code}`,
        severity: "HIGH",
        message: "The disk is at 97%.",
        owner: member.email,
        place: { workshop: "Quay" },
        tags: ["motor"],
      },
    };

    // No secret: refused, with what to send.
    const bare = await admin.evaluate(
      async (where) => (await fetch(where, { method: "POST", credentials: "omit" })).status,
      `/api/teamos/hooks/${hook.id}/`
    );
    expect(bare).toBe(401);

    // The alert makes a work item, by the System user, with its fields.
    const first = await deliver(admin, hook.id, secret, alert);
    expect(first.status).toBe(201);
    const item = (first.body as unknown as Made).work_item;
    expect(item.key).toBe(`${code}-1`);
    expect(item.url.endsWith(`/${scenario.slug}/browse/${code}-1/`)).toBe(true);
    const issue = (await call(admin, "GET", `${plane}/issues/${item.id}/`)).body;
    expect(issue.name).toBe(`Disk full ${code}`);
    expect(issue.priority).toBe("high");
    expect(issue.assignee_ids).toEqual([them.id]);
    // The System user joins the workspace with its first change there, so the members are read now.
    const people = (await call(admin, "GET", `/api/workspaces/${scenario.slug}/members/`)).body as unknown as {
      member: { id: string; is_bot: boolean; first_name: string };
    }[];
    const system = people.find((p) => p.member.id === issue.created_by)?.member;
    expect(system?.first_name).toBe("System");
    expect(system?.is_bot).toBe(true);
    const fieldsUrl = `/api/teamos/workspaces/${scenario.slug}/projects/${projectId}/work-items/${item.id}/fields/`;
    const texts = async () => ((await call(admin, "GET", fieldsUrl)).body.fields as Field[]).map((f) => f.text);
    expect(await texts()).toEqual(["Quay", "Motor"]);

    // The same alert id again: the same work item, updated.
    const second = await deliver(admin, hook.id, secret, {
      alert: { ...alert.alert, title: `Disk still full ${code}`, place: { workshop: "Pier" } },
    });
    expect(second.status).toBe(200);
    expect((second.body as unknown as Made).created).toBe(false);
    expect((second.body as unknown as Made).work_item.id).toBe(item.id);
    expect((await call(admin, "GET", `${plane}/issues/${item.id}/`)).body.name).toBe(`Disk still full ${code}`);
    expect(await texts()).toEqual(["Pier", "Motor"]);

    // The template's rule holds: nothing is made without a workshop.
    const missing = await deliver(admin, hook.id, secret, { alert: { ...alert.alert, id: `B-${code}`, place: {} } });
    expect(missing.status).toBe(400);
    expect(missing.body.error).toBe(
      `Work item not created: the Hooks ${code} template "Alert" requires "Workshop ${code}". This delivery has no ` +
        `value for it: check where the hook "Monitoring" maps it from, and that the sender sends it.`
    );

    // A new secret stops the old one.
    const renewed = await call(admin, "POST", `${hooks}${hook.id}/secret/`);
    expect(renewed.status).toBe(200);
    const newSecret = renewed.body.secret as string;
    const old = await deliver(admin, hook.id, secret, alert);
    expect(old.status).toBe(403);
    expect(old.body.error).toBe(
      "This is not the hook's secret: it may have been replaced by a new one. Ask an admin of the project for it."
    );
    expect((await deliver(admin, hook.id, newSecret, { alert: { ...alert.alert, id: `C-${code}` } })).status).toBe(201);

    // Paused, then removed.
    expect((await call(admin, "PATCH", `${hooks}${hook.id}/`, { paused: true })).status).toBe(200);
    const paused = await deliver(admin, hook.id, newSecret, alert);
    expect(paused.status).toBe(409);
    expect(paused.body.error).toBe(
      `The hook "Monitoring" is paused: an admin of the Hooks ${code} project turns it back on.`
    );
    expect((await call(admin, "DELETE", `${hooks}${hook.id}/`)).status).toBe(200);
    expect((await deliver(admin, hook.id, newSecret, alert)).status).toBe(404);
  } finally {
    if (projectId) await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/archive/`);
  }
});
