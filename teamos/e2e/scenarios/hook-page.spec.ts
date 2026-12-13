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

/** A delivery as another system sends it: no session cookie, the secret in a header. Only the status comes back. */
async function deliver(page: Page, address: string, secret: string, body: object): Promise<number> {
  return page.evaluate(
    async ({ where, what, key }) =>
      (
        await fetch(where, {
          method: "POST",
          credentials: "omit",
          headers: { "Content-Type": "application/json", Authorization: `Bearer ${key}` },
          body: JSON.stringify(what),
        })
      ).status,
    { where: address.startsWith("http") ? new URL(address).pathname : address, what: body, key: secret }
  );
}

/**
 * "Hooks" in Plane's project settings (apps/web/teamos/components/hooks/): an admin of the project adds a hook in
 * its form, reads its secret once, and after deliveries from "another system" reads the hook's delivery log: what
 * was created and updated, and each refusal with the reason the sender got, with what was sent when it was kept.
 * A new secret stops the old one; a paused hook's refusal is logged too; removing it goes back to the list. A
 * member of the project sees no "Hooks" in the menu, and at its address gets the reason. The secrets stay in the
 * test's memory: nothing compares or prints them.
 */
test("An admin adds a hook in Plane's project settings and reads its delivery log", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const member = scenario.people.findLast((p) => p.plane_role === "member");
  if (!root || !member) throw new Error(`${scenario.company.id} needs an admin and a member.`);
  const code = `K${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  let projectId = "";

  try {
    const made = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Hook page ${code}`,
      identifier: code,
      network: 2,
    });
    expect(made.status).toBe(201);
    projectId = made.body.id as string;
    const other = await signedIn(member.key);
    await other.goto(`/${scenario.slug}/teamos/`);
    const them = (await call(other, "GET", "/api/users/me/")).body as { id: string };
    const joined = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/members/`, {
      members: [{ member_id: them.id, role: 15 }],
    });
    expect(joined.status).toBe(201);
    const template = await call(
      admin,
      "POST",
      `/api/teamos/workspaces/${scenario.slug}/projects/${projectId}/templates/`,
      {
        name: "Alert",
        is_default: true,
        fields: [{ label: `Workshop ${code}`, type: "text", required: true }],
      }
    );
    expect(template.status).toBe(201);

    // The list, and the form.
    const settings = `/${scenario.slug}/settings/projects/${projectId}`;
    await admin.goto(`${settings}/hooks/`);
    await expect(admin.getByRole("link", { name: "Hooks" })).toBeVisible();
    await expect(admin.getByRole("heading", { name: "Hooks", exact: true })).toBeVisible();
    await expect(admin.getByText("No hooks yet.")).toBeVisible();
    await admin.getByRole("button", { name: "Add a hook" }).click();
    const dialog = admin.getByRole("dialog");
    await dialog.getByRole("textbox", { name: "Name", exact: true }).first().fill("Monitoring");
    await dialog.getByRole("textbox", { name: "What it is for" }).fill("Alerts from the monitoring tool");
    const parts = dialog.getByRole("group", { name: "Where each part is in the sender's JSON" });
    await parts.getByRole("textbox", { name: "Name", exact: true }).fill("{alert.title");
    await parts.getByRole("textbox", { name: "External id" }).fill("{alert.id}");
    await dialog
      .getByRole("group", { name: 'The fields of "Alert"' })
      .getByRole("textbox", { name: `Workshop ${code} (required)` })
      .fill("{alert.workshop}");
    await dialog.getByRole("button", { name: "Add the hook" }).click();
    await expect(dialog.getByRole("alert")).toHaveText('Name: a brace is not closed in "{alert.title".');
    await parts.getByRole("textbox", { name: "Name", exact: true }).fill("{alert.title}");
    await dialog.getByRole("button", { name: "Add the hook" }).click();

    // The secret, shown this once.
    const shown = admin.getByRole("dialog", { name: 'The secret of "Monitoring"' });
    await expect(shown.getByText("Copy it now and give it to the system that sends")).toBeVisible();
    const secret = await shown.getByRole("textbox", { name: "Secret" }).inputValue();
    const address = await shown.getByRole("textbox", { name: "Address" }).inputValue();
    expect(secret.startsWith("teamos_hook_")).toBe(true);
    expect(address).toContain("/api/teamos/hooks/");
    await shown.getByRole("button", { name: "Done" }).click();
    const row = admin.getByRole("row").filter({ hasText: "Monitoring" });
    await expect(row.getByText("None yet")).toBeVisible();

    // Deliveries: one made, the same id again, one the template refuses, one with a wrong secret.
    const alert = { alert: { id: `A-${code}`, title: "Disk full", workshop: "Quay" } };
    expect(await deliver(admin, address, secret, alert)).toBe(201);
    expect(await deliver(admin, address, secret, { alert: { ...alert.alert, title: "Disk still full" } })).toBe(200);
    expect(await deliver(admin, address, secret, { alert: { id: `B-${code}`, title: "No workshop" } })).toBe(400);
    expect(await deliver(admin, address, "teamos_hook_not-the-secret", alert)).toBe(403);

    // The hook's page and its log.
    await admin.reload();
    await expect(row.getByText("Refused")).toBeVisible();
    await row.getByRole("link", { name: "Monitoring" }).click();
    await expect(admin.getByRole("heading", { name: "Monitoring" })).toBeVisible();
    const log = admin.getByRole("region", { name: "Delivery log" });
    await expect(log.getByText("1 work item created, 1 updated, 2 deliveries refused.")).toBeVisible();
    await expect(log.getByRole("row")).toHaveCount(5);
    const wrong = log.getByRole("row").filter({ hasText: "403" });
    await expect(
      wrong.getByText(
        "This is not the hook's secret: it may have been replaced by a new one. Ask an admin of the project for it."
      )
    ).toBeVisible();
    const missing = log.getByRole("row").filter({ hasText: `B-${code}` });
    await expect(missing.getByText(`requires "Workshop ${code}"`, { exact: false })).toBeVisible();
    const createdRow = log.getByRole("row").filter({ has: admin.getByText("Created", { exact: true }) });
    await expect(createdRow.getByRole("link", { name: `${code}-1` })).toBeVisible();
    await expect(createdRow.getByText("Disk still full")).toBeVisible();

    await wrong.getByRole("button", { name: /^The delivery of / }).click();
    const details = admin.getByRole("dialog");
    await expect(details.getByText("Not kept: it did not carry the hook's secret.")).toBeVisible();
    await details.getByRole("button", { name: "Close" }).click();
    await createdRow.getByRole("button", { name: /^The delivery of / }).click();
    await expect(details.getByText('"title": "Disk full"')).toBeVisible();
    await expect(details.getByText(`A-${code}`).first()).toBeVisible();
    await details.getByRole("button", { name: "Close" }).click();

    await log.getByRole("combobox", { name: "Show" }).click();
    await admin.getByRole("option", { name: "Refused", exact: true }).click();
    await expect(log.getByRole("row")).toHaveCount(3);

    // A new secret stops the old one.
    await admin.getByRole("button", { name: "New secret", exact: true }).click();
    await admin.getByRole("dialog").getByRole("button", { name: "Make a new secret" }).click();
    const renewed = admin.getByRole("dialog", { name: 'The secret of "Monitoring"' });
    const newSecret = await renewed.getByRole("textbox", { name: "Secret" }).inputValue();
    expect(newSecret === secret).toBe(false);
    await renewed.getByRole("button", { name: "Done" }).click();
    expect(await deliver(admin, address, secret, alert)).toBe(403);
    expect(await deliver(admin, address, newSecret, alert)).toBe(200);

    // Paused: refused, and the refusal is in the log.
    await admin.getByRole("button", { name: "Pause", exact: true }).click();
    // exact: the toast's heading, 'Paused "Monitoring"', is a heading with that name too.
    await expect(admin.getByRole("heading", { name: "Monitoring" }).getByText("Paused", { exact: true })).toBeVisible();
    expect(await deliver(admin, address, newSecret, alert)).toBe(409);
    await log.getByRole("button", { name: "Reload" }).click();
    await expect(
      log.getByText(`The hook "Monitoring" is paused: an admin of the Hook page ${code} project turns it back on.`)
    ).toBeVisible();

    // A member of the project: no "Hooks" in the menu, and the reason at its address.
    await other.goto(`${settings}/templates/`);
    await expect(other.getByRole("link", { name: "Templates" })).toBeVisible();
    await expect(other.getByRole("link", { name: "Hooks" })).toHaveCount(0);
    await other.goto(`${settings}/hooks/`);
    await expect(
      other.getByText(
        `Only an admin of the Hook page ${code} project, or of the workspace, sees and changes its hooks.`
      )
    ).toBeVisible();

    // Removed: back to the list.
    await admin.getByRole("button", { name: "Remove", exact: true }).click();
    await admin.getByRole("dialog").getByRole("button", { name: "Remove", exact: true }).click();
    await expect(
      admin.getByText(
        'Removed the hook "Monitoring" and its delivery log. Its address no longer takes deliveries; the work items it made stay.'
      )
    ).toBeVisible();
    await expect(admin.getByText("No hooks yet.")).toBeVisible();
    expect(await deliver(admin, address, newSecret, alert)).toBe(404);
  } finally {
    if (projectId) await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/archive/`);
  }
});
