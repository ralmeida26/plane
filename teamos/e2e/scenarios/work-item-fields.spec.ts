import type { Page } from "@playwright/test";
import { expect, test } from "../fixtures";

type Field = { key: string; label: string; value: string | boolean | null; text: string };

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

/**
 * A work item template in Plane's "Create new work item" form: the project's default template is picked when the
 * form opens and fills the title and priority; its fields are typed in the form, the title takes the workshop's
 * name, and the values are stored as data. The work item shows them under "Fields", where they are changed. A
 * template removed while the form is open is refused with the reason, in Plane's own message.
 */
test("The Create work item form asks for the template's fields and stores their values", async ({
  scenario,
  signedIn,
}) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  if (!root) throw new Error(`${scenario.company.id} needs an admin.`);
  const page = await signedIn(root.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const code = `F${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const project = await call(page, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
    name: `Surveys ${code}`,
    identifier: code,
    network: 2,
  });
  expect(project.status).toBe(201);
  const projectId = project.body.id as string;
  const templates = `/api/teamos/workspaces/${scenario.slug}/projects/${projectId}/templates/`;
  const survey = await call(page, "POST", templates, {
    name: "Workshop survey",
    is_default: true,
    title: "Survey at {Workshop name}",
    priority: "high",
    fields: [
      { label: "Workshop name", type: "text", required: true },
      { label: "Cover", type: "choice", options: ["Motor", "Property"] },
    ],
  });
  expect(survey.status).toBe(201);

  await page.goto(`/${scenario.slug}/projects/${projectId}/issues/`);
  await page.getByRole("button", { name: "Add work item" }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("combobox", { name: "Template" })).toHaveText("Workshop survey (default)");
  const title = dialog.getByPlaceholder("Title");
  await expect(title).toHaveValue("Survey at {Workshop name}");
  await dialog.getByRole("textbox", { name: "Workshop name *" }).fill("Harbour Motors");
  await expect(title).toHaveValue("Survey at Harbour Motors");
  await dialog.getByRole("combobox", { name: "Cover" }).click();
  await page.getByRole("option", { name: "Property", exact: true }).click();
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  await expect(dialog).toBeHidden();

  const listed = await call(page, "GET", `/api/workspaces/${scenario.slug}/projects/${projectId}/issues/`);
  const results = (listed.body.results ?? listed.body) as { id: string; name: string; priority: string }[];
  const item = results.find((r) => r.name === "Survey at Harbour Motors");
  expect(item?.priority).toBe("high");
  const fieldsUrl = `/api/teamos/workspaces/${scenario.slug}/projects/${projectId}/work-items/${item?.id}/fields/`;
  const stored = (await call(page, "GET", fieldsUrl)).body.fields as Field[];
  expect(stored.map((f) => [f.key, f.text])).toEqual([
    ["workshop_name", "Harbour Motors"],
    ["cover", "Property"],
  ]);

  // The work item's page: "Fields" in its properties, changed in place.
  await page.goto(`/${scenario.slug}/browse/${code}-1/`);
  await expect(page.getByRole("button", { name: "Fields" })).toBeVisible();
  const name = page.getByRole("textbox", { name: "Workshop name" });
  await expect(name).toHaveValue("Harbour Motors");
  await page.getByRole("combobox", { name: "Cover" }).selectOption({ label: "Motor" });
  await name.fill("Harbour Motors Ltd");
  await name.press("Enter");
  await expect
    .poll(async () => ((await call(page, "GET", fieldsUrl)).body.fields as Field[]).map((f) => f.text))
    .toEqual(["Harbour Motors Ltd", "Motor"]);

  // The template is removed while the form is open: Plane's form shows the server's reason.
  await page.goto(`/${scenario.slug}/projects/${projectId}/issues/`);
  await page.getByRole("button", { name: "Add work item" }).first().click();
  await expect(dialog.getByRole("combobox", { name: "Template" })).toHaveText("Workshop survey (default)");
  expect((await call(page, "DELETE", `${templates}${survey.body.id as string}/`)).status).toBe(200);
  await dialog.getByRole("textbox", { name: "Workshop name *" }).fill("Quay Garage");
  await dialog.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page
      .getByText(
        `The template "Workshop survey" is no longer in the Surveys ${code} project: it may have been removed. ` +
          "Choose another template, or reload the page."
      )
      // The toast, and its copy for screen readers.
      .first()
  ).toBeVisible();
});
