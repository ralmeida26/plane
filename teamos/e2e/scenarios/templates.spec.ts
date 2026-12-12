import { expect, test } from "../fixtures";

type Template = { id: string; name: string; fields: { key: string; label: string; required: boolean }[] };

/**
 * Work item templates under "Templates" in Plane's project settings: an admin of the project adds one with a
 * field of its own, changes it and removes it, each in the audit trail; a member of the workspace who is not in
 * the project is refused with the reason. The project is made through Plane's own API, as its create form does.
 */
test("An admin adds, changes and removes a work item template in Plane's project settings", async ({
  scenario,
  signedIn,
}) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const other = scenario.people.find((p) => p.plane_role === "member");
  if (!root || !other) throw new Error(`${scenario.company.id} needs an admin and a member.`);
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  const identifier = `T${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const project = await admin.evaluate(
    async ({ slug, code }) => {
      const answer = await fetch(`/api/workspaces/${slug}/projects/`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: `Claims ${code}`, identifier: code, network: 2 }),
      });
      return { status: answer.status, ...((await answer.json()) as { id: string; name: string }) };
    },
    { slug: scenario.slug, code: identifier }
  );
  expect(project.status).toBe(201);

  await admin.goto(`/${scenario.slug}/settings/projects/${project.id}/templates/`);
  await expect(admin.getByRole("link", { name: "Templates" })).toBeVisible();
  await expect(admin.getByRole("heading", { name: "Templates", exact: true })).toBeVisible();
  await expect(admin.getByText("No templates yet.")).toBeVisible();

  await admin.getByRole("button", { name: "Add a template" }).click();
  const dialog = admin.getByRole("dialog");
  await dialog.getByRole("textbox", { name: "Name", exact: true }).fill("Workshop survey");
  await dialog
    .getByRole("textbox", { name: "What it is for (shown in the create form)" })
    .fill("A survey at a workshop");
  await dialog.getByRole("button", { name: "Add a field" }).click();
  await dialog.getByRole("textbox", { name: "Field 1" }).fill("Workshop name");
  await dialog.getByRole("checkbox", { name: "Required", exact: true }).click();
  await dialog.getByRole("textbox", { name: "Title" }).fill("Survey at {Workshop name}");
  await dialog.getByRole("textbox", { name: "Description" }).fill("Check the car.\n- Photos\n- Estimate");
  await dialog.getByRole("button", { name: "Add the template" }).click();
  await expect(admin.getByText('Added "Workshop survey"')).toBeVisible();
  const row = admin.getByRole("row").filter({ hasText: "Workshop survey" });
  await expect(row.getByText("Workshop name (required)")).toBeVisible();

  const listed = await admin.evaluate(
    async ({ slug, id }) => {
      const answer = await fetch(`/api/teamos/workspaces/${slug}/projects/${id}/templates/`, {
        credentials: "include",
      });
      return ((await answer.json()) as { templates: (Template & { title: string; description_html: string })[] })
        .templates;
    },
    { slug: scenario.slug, id: project.id }
  );
  expect(listed).toHaveLength(1);
  expect(listed[0].fields.map((f) => [f.key, f.label, f.required])).toEqual([["workshop_name", "Workshop name", true]]);
  expect(listed[0].title).toBe("Survey at {Workshop name}");
  expect(listed[0].description_html).toBe(
    "<p>Check the car.</p><ul><li><p>Photos</p></li><li><p>Estimate</p></li></ul>"
  );

  await row.getByRole("button", { name: "Edit the template Workshop survey" }).click();
  await dialog.getByRole("textbox", { name: "Name", exact: true }).fill("Workshop visit");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(admin.getByText('Saved "Workshop visit"')).toBeVisible();

  await admin
    .getByRole("row")
    .filter({ hasText: "Workshop visit" })
    .getByRole("button", { name: "Remove the template Workshop visit" })
    .click();
  await expect(admin.getByText('Removed "Workshop visit". New work items no longer offer it.')).toBeVisible();
  await expect(admin.getByText("No templates yet.")).toBeVisible();

  const trail = await admin.evaluate(async (slug) => {
    const answer = await fetch(`/api/teamos/workspaces/${slug}/audit/?area=project&limit=3`, {
      credentials: "include",
    });
    return ((await answer.json()) as { entries: { action: string; summary: string }[] }).entries.map((e) => e.summary);
  }, scenario.slug);
  expect(trail).toEqual([
    `Removed the work item template "Workshop visit" from the ${project.name} project`,
    `Changed the work item template "Workshop visit" of the ${project.name} project`,
    `Added the work item template "Workshop survey" to the ${project.name} project`,
  ]);

  // A member of the workspace who is not in the project sees no templates, and is told why.
  const page = await signedIn(other.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const refused = await page.evaluate(
    async ({ slug, id }) => {
      const answer = await fetch(`/api/teamos/workspaces/${slug}/projects/${id}/templates/`, {
        credentials: "include",
      });
      return { status: answer.status, error: ((await answer.json()) as { error: string }).error };
    },
    { slug: scenario.slug, id: project.id }
  );
  expect(refused).toEqual({
    status: 403,
    error: `You are not a member of the ${project.name} project, so you cannot see its templates.`,
  });
});
