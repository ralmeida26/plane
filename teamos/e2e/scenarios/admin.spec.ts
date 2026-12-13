import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

type Answer = { status: number; body: Record<string, unknown> };

async function call(page: Page, method: string, path: string, body?: object): Promise<Answer> {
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

/**
 * The Admin page, for whoever may manage the company set-up: the set-up checklist and the scheduled rules; a task type
 * and an intake template added through their dialogs, a refusal with its reason, both retired; a setting no
 * other scenario reads changed and set back; and those changes found in the audit log. Someone who may not edit
 * the chart has no Admin link, and the page tells them who uses it.
 */
test("The Admin page keeps the task types, intake templates and settings, with the audit log", async ({
  scenario,
  signedIn,
}) => {
  const editor =
    scenario.people.find((p) => p.expect.may["Manage the company set-up"]?.[0] === "yes" && p.plane_role !== "admin") ??
    scenario.people.find((p) => p.plane_role === "admin");
  const other = scenario.people.find(
    (p) => p.plane_role !== "guest" && p.expect.may["Manage the company set-up"]?.[0] === "no"
  );
  const department = (scenario.company.departments as { name: string }[])[0]?.name;
  if (!editor || !other || !department)
    throw new Error(
      `${scenario.company.id} needs a department, someone who may edit the chart and someone who may not.`
    );
  const code = Date.now().toString(36).slice(-5).toUpperCase();
  const typeName = `Survey ${code}`;
  const intakeName = `Notice ${code}`;
  const base = `/api/teamos/workspaces/${scenario.slug}`;
  const page = await signedIn(editor.key);
  await page.goto(`/${scenario.slug}/teamos/`);

  try {
    // The TeamOS sidebar leads to it; Set up is its first tab.
    await page
      .getByRole("link", { name: "Admin", exact: true })
      .and(page.locator(`[href="/${scenario.slug}/teamos/admin/"]`))
      .click();
    await expect(page.getByRole("heading", { level: 1, name: "Admin" })).toBeVisible();
    await Promise.all(
      ["Tasks project", "States", "Project members"].map((check) =>
        expect(page.getByRole("listitem", { name: check })).toBeVisible()
      )
    );
    await expect(page.getByRole("heading", { name: "Scheduled rules" })).toBeVisible();
    await expect(page.getByText("Make scheduled tasks", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Run the rules now" })).toBeVisible();

    // A task type, through its dialog.
    await page.getByRole("tab", { name: "Task types" }).click();
    await expect(page).toHaveURL(/tab=task-types/);
    await page.getByRole("button", { name: "Add a task type" }).click();
    let dialog = page.getByRole("dialog", { name: "Add a task type" });
    await dialog.getByRole("textbox", { name: "Name", exact: true }).fill(typeName);
    await dialog.getByRole("combobox", { name: "Default department" }).click();
    await page.getByRole("option", { name: department, exact: true }).click();
    await dialog.getByRole("spinbutton", { name: "Turnaround (working days)" }).fill("2");
    await dialog.getByRole("button", { name: "Add a field" }).click();
    await dialog.getByRole("textbox", { name: "Field 1", exact: true }).fill(`Outcome ${code}`);
    await dialog.getByRole("combobox", { name: "Type" }).click();
    await page.getByRole("option", { name: "Choice", exact: true }).click();
    await dialog.getByRole("textbox", { name: "Options (comma between)" }).fill("Pass, Fail");
    await dialog.getByRole("button", { name: "Add a schedule" }).click();
    await dialog.getByRole("button", { name: "Add the task type" }).click();
    await expect(dialog).toBeHidden();
    const typeRow = page.getByRole("row", { name: typeName });
    await expect(typeRow).toContainText(department);
    await expect(typeRow).toContainText("2 working days");
    await expect(typeRow).toContainText(`Asks for Outcome ${code}`);
    await expect(typeRow).toContainText("Every week on Mon");

    // The same name again is refused, and the dialog says why.
    await page.getByRole("button", { name: "Add a task type" }).click();
    dialog = page.getByRole("dialog", { name: "Add a task type" });
    await dialog.getByRole("textbox", { name: "Name", exact: true }).fill(typeName);
    await dialog.getByRole("button", { name: "Add the task type" }).click();
    await expect(dialog.getByRole("alert")).toHaveText(`There is already a task type called "${typeName}".`);
    await dialog.getByRole("button", { name: "Cancel" }).click();

    // An intake template that starts it.
    await page.getByRole("tab", { name: "Intake templates" }).click();
    await page.getByRole("button", { name: "Add an intake template" }).click();
    dialog = page.getByRole("dialog", { name: "Add an intake template" });
    await dialog.getByRole("textbox", { name: "Name", exact: true }).fill(intakeName);
    await dialog.getByRole("button", { name: "Add a field" }).click();
    await dialog.getByRole("textbox", { name: "Field 1", exact: true }).fill(`Reference ${code}`);
    await dialog.getByRole("textbox", { name: "Title of the record" }).fill(`Notice {reference_${code.toLowerCase()}}`);
    await dialog.getByRole("checkbox", { name: typeName }).click();
    await dialog.getByRole("button", { name: "Add the intake template" }).click();
    await expect(dialog).toBeHidden();
    const intakeRow = page.getByRole("row", { name: intakeName });
    await expect(intakeRow).toContainText(`Notice {reference_${code.toLowerCase()}}`);
    await expect(intakeRow).toContainText(typeName);

    // Retired: the template first, as it starts the type.
    await intakeRow.getByRole("button", { name: `Retire ${intakeName}` }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Retire the intake template" }).click();
    await expect(toast(page, `Retired "${intakeName}".`)).toBeVisible();
    await expect(intakeRow).toBeHidden();
    await page.getByRole("tab", { name: "Task types" }).click();
    await typeRow.getByRole("button", { name: `Retire ${typeName}` }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Retire the task type" }).click();
    await expect(toast(page, `Retired "${typeName}".`)).toBeVisible();
    await expect(typeRow).toBeHidden();

    // A setting, changed and set back to its default.
    await page.getByRole("tab", { name: "Settings" }).click();
    const archive = page.getByRole("spinbutton", { name: "Days after Done before a ticket is archived" });
    await expect(archive).toHaveValue("30");
    await archive.fill("45");
    await expect(page.getByText("Not saved yet")).toBeVisible();
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(toast(page, "Saved 1 setting")).toBeVisible();
    await page.reload();
    await expect(page.getByRole("spinbutton", { name: "Days after Done before a ticket is archived" })).toHaveValue(
      "45"
    );
    await page.getByRole("button", { name: "Back to default: Days after Done before a ticket is archived" }).click();
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByRole("spinbutton", { name: "Days after Done before a ticket is archived" })).toHaveValue(
      "30"
    );
    await expect(page.getByText("Not saved yet")).toHaveCount(0);

    // Retention: how long notifications, deliveries and the audit trail are kept. Only an admin of the workspace
    // changes the audit trail's.
    const retention = page.getByRole("group", { name: "Retention" });
    await expect(retention.getByRole("spinbutton", { name: "Days a notification is kept" })).toHaveValue("90");
    await expect(retention.getByRole("spinbutton", { name: "Days a hook's delivery is kept" })).toHaveValue("30");
    const audit = retention.getByRole("spinbutton", { name: "Days the audit trail keeps a change" });
    await expect(audit).toHaveValue("0");
    if (editor.plane_role === "admin") await expect(audit).toBeEnabled();
    else {
      await expect(audit).toBeDisabled();
      await expect(
        retention.getByText("Only an admin of the workspace changes how long the audit trail keeps a change", {
          exact: false,
        })
      ).toBeVisible();
      const refused = await call(page, "PATCH", `${base}/settings/`, { audit_days: 30 });
      expect(refused.status).toBe(403);
      expect(refused.body.code).toBe("admin_only");
    }

    // The audit log has all of it.
    await page.getByRole("tab", { name: "Audit log" }).click();
    const log = page.getByRole("region", { name: "Audit log" });
    await log.getByRole("textbox", { name: "Find" }).fill(code);
    await log.getByRole("button", { name: "Search" }).click();
    await Promise.all(
      [
        `Added the task type "${typeName}"`,
        `Added the intake template "${intakeName}"`,
        `Retired the intake template "${intakeName}"`,
        `Retired the task type "${typeName}"`,
      ].map((change) => expect(log.getByRole("cell", { name: change })).toBeVisible())
    );
    await log.getByRole("button", { name: "Clear the filters" }).click();
    await expect(log.getByRole("textbox", { name: "Find" })).toHaveValue("");
    await log.getByRole("combobox", { name: "Area" }).click();
    await page.getByRole("option", { name: "Settings", exact: true }).click();
    await expect(
      log.getByRole("cell", { name: "Changed settings: Days after Done before a ticket is archived, 30 → 45" }).first()
    ).toBeVisible();
  } finally {
    expect((await call(page, "PATCH", `${base}/settings/`, { archive_days: 30 })).status).toBe(200);
    const types = (await call(page, "GET", `${base}/task-types/`)).body.types as { id: string; name: string }[];
    const intakes = (await call(page, "GET", `${base}/intake-templates/`)).body.templates as {
      id: string;
      name: string;
    }[];
    // The intake templates first: a task type an intake template starts is not retired.
    await Promise.all(
      intakes
        .filter((t) => t.name === intakeName)
        .map((left) => call(page, "DELETE", `${base}/intake-templates/${left.id}/`))
    );
    await Promise.all(
      types.filter((t) => t.name === typeName).map((left) => call(page, "DELETE", `${base}/task-types/${left.id}/`))
    );
  }

  // Someone who may not edit the chart has no link, and is told who uses the page.
  const reader = await signedIn(other.key);
  await reader.goto(`/${scenario.slug}/teamos/`);
  await expect(reader.getByRole("heading", { level: 1, name: "TeamOS" })).toBeVisible();
  await expect(reader.locator(`[href="/${scenario.slug}/teamos/admin/"]`)).toHaveCount(0);
  await reader.goto(`/${scenario.slug}/teamos/admin/`);
  await expect(
    reader.getByText(
      "Only an admin of the workspace, or a role that may manage the company set-up, uses the Admin page."
    )
  ).toBeVisible();
  await expect(reader.getByRole("tab", { name: "Task types" })).toHaveCount(0);
});
