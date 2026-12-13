import { expect, test } from "../fixtures";

type Answer = { status: number; body: Record<string, unknown> & { error?: string } };

/**
 * Task types and intake templates, through the API (their pages come with the Admin page): someone who may
 * manage the company set-up adds two types, one following the other on an answer, and an intake template that starts
 * the first; each change is in the audit trail; a member reads them and is refused a change with the reason.
 * What the scenario added is retired at the end.
 */
test("Task types and intake templates are kept by whoever may manage the company set-up, with the audit trail", async ({
  scenario,
  signedIn,
}) => {
  const editor =
    scenario.people.find((p) => p.expect.may["Manage the company set-up"]?.[0] === "yes" && p.plane_role !== "admin") ??
    scenario.people.find((p) => p.plane_role === "admin");
  const other = scenario.people.find(
    (p) => p.plane_role !== "guest" && p.expect.may["Manage the company set-up"]?.[0] === "no"
  );
  if (!editor || !other)
    throw new Error(`${scenario.company.id} needs someone who may edit the chart and someone who may not.`);
  const code = Date.now().toString(36).slice(-5).toUpperCase();
  const page = await signedIn(editor.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const call = (method: string, path: string, data?: object) =>
    page.evaluate(
      async ({ slug, verb, where, sent }) => {
        const answer = await fetch(`/api/teamos/workspaces/${slug}/${where}`, {
          method: verb,
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          ...(sent ? { body: JSON.stringify(sent) } : {}),
        });
        return { status: answer.status, body: await answer.json() } as Answer;
      },
      { slug: scenario.slug, verb: method, where: path, sent: data }
    );
  const added: { path: string }[] = [];

  try {
    const listing = await call("GET", "task-types/");
    expect(listing.status).toBe(200);
    const departments = (listing.body.options as { departments: { id: string; name: string }[] }).departments;
    expect(departments.length).toBeGreaterThan(0);
    const department = departments[0];

    const repair = await call("POST", "task-types/", {
      name: `Repair ${code}`,
      default_department_id: department.id,
    });
    expect(repair.status).toBe(201);
    added.unshift({ path: `task-types/${String(repair.body.id)}/` });

    const inspection = await call("POST", "task-types/", {
      name: `Inspection ${code}`,
      default_department_id: department.id,
      default_priority: "high",
      turnaround_days: 3,
      fields: [{ label: `Outcome ${code}`, type: "choice", options: ["Pass", "Fail"], required: true }],
    });
    expect(inspection.status).toBe(201);
    added.unshift({ path: `task-types/${String(inspection.body.id)}/` });
    expect(inspection.body.default_department).toBe(department.name);
    const outcome = (inspection.body.fields as { options: { id: string; label: string }[] }[])[0];
    const fail = outcome.options.find((o) => o.label === "Fail");

    const follows = await call("PATCH", `task-types/${String(inspection.body.id)}/`, {
      transitions: [{ to_type_id: repair.body.id, when_option_id: fail?.id }],
    });
    expect(follows.status).toBe(200);
    expect(follows.body.transitions).toMatchObject([{ to_type: `Repair ${code}`, when: `Outcome ${code}: Fail` }]);

    const intake = await call("POST", "intake-templates/", {
      name: `New claim ${code}`,
      title_pattern: "Claim {reference}",
      fields: [{ label: `Reference ${code}`, required: true }],
      first_type_ids: [inspection.body.id],
    });
    // The title names a field by its key or its label: this one's key is reference_<code>.
    expect(intake.status).toBe(400);
    expect(intake.body.error).toBe("The title uses {reference}, which is not one of this template's fields.");
    const made = await call("POST", "intake-templates/", {
      name: `New claim ${code}`,
      title_pattern: `Claim {Reference ${code}}`,
      fields: [{ label: `Reference ${code}`, required: true }],
      first_type_ids: [inspection.body.id],
    });
    expect(made.status).toBe(201);
    added.unshift({ path: `intake-templates/${String(made.body.id)}/` });
    expect(made.body.first_types).toMatchObject([{ name: `Inspection ${code}` }]);

    const kept = await call("DELETE", `task-types/${String(inspection.body.id)}/`);
    expect(kept).toEqual({
      status: 409,
      body: expect.objectContaining({
        error: `The intake template "New claim ${code}" starts with this type: change the template first.`,
      }),
    });

    const trail = await call("GET", `audit/?area=settings&q=${code}&limit=10`);
    expect((trail.body.entries as { summary: string }[]).map((e) => e.summary)).toEqual([
      `Added the intake template "New claim ${code}"`,
      `Changed the task type "Inspection ${code}": what follows`,
      `Added the task type "Inspection ${code}"`,
      `Added the task type "Repair ${code}"`,
    ]);

    const reader = await signedIn(other.key);
    await reader.goto(`/${scenario.slug}/teamos/`);
    const seen = await reader.evaluate(async (slug) => {
      const read = await fetch(`/api/teamos/workspaces/${slug}/task-types/`, { credentials: "include" });
      const write = await fetch(`/api/teamos/workspaces/${slug}/intake-templates/`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: "Not mine" }),
      });
      const types = (await read.json()) as { can_edit: boolean; types: { name: string }[] };
      return {
        can_edit: types.can_edit,
        names: types.types.map((t) => t.name),
        status: write.status,
        error: ((await write.json()) as { error: string }).error,
      };
    }, scenario.slug);
    expect(seen.can_edit).toBe(false);
    expect(seen.names).toEqual(expect.arrayContaining([`Inspection ${code}`, `Repair ${code}`]));
    expect(seen.status).toBe(403);
    expect(seen.error).toBe(
      "You may not change intake templates: only an admin of the workspace, or a role that may manage the company set-up, changes them."
    );
  } finally {
    // One after another: the intake template before the type it starts.
    await added.reduce(
      (before, { path }) => before.then(async () => expect((await call("DELETE", path)).status).toBe(200)),
      Promise.resolve()
    );
  }
});
