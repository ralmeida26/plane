import { expect, test } from "../fixtures";

type Listing = { settings: { key: string; value: unknown }[]; can_edit: boolean; changed?: string[]; error?: string };

/**
 * The workspace's own settings: someone who may manage the company set-up changes them, the change is in the audit
 * trail, and the Org structure page calls a level by the company's word. Someone who may not is refused with
 * the reason. The word is set back to "Level" at the end, since the other scenarios read the page too.
 */
test("Settings changes are kept in the audit trail, and the level word reaches the Org structure page", async ({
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
  const page = await signedIn(editor.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const change = (body: object) =>
    page.evaluate(
      async ({ slug, data }) => {
        const answer = await fetch(`/api/teamos/workspaces/${slug}/settings/`, {
          method: "PATCH",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        });
        return { status: answer.status, body: (await answer.json()) as Listing };
      },
      { slug: scenario.slug, data: body }
    );

  try {
    const changed = await change({ level_term: "Band", open_task_limit: 12 });
    expect(changed.status).toBe(200);
    expect(changed.body.changed).toEqual(["level_term", "open_task_limit"]);

    const trail = await page.evaluate(async (slug) => {
      const answer = await fetch(`/api/teamos/workspaces/${slug}/audit/?area=settings&limit=1`, {
        credentials: "include",
      });
      return ((await answer.json()) as { entries: { summary: string; actor: { name: string } }[] }).entries[0];
    }, scenario.slug);
    expect(trail.summary).toBe(
      'Changed settings: What a step of the ladder is called, "Level" → "Band"; Open tasks before a warning, 10 → 12'
    );

    await page.goto(`/${scenario.slug}/teamos/structure/?part=levels`);
    await expect(page.getByRole("tab", { name: "Bands" })).toBeVisible();
    await expect(page.getByRole("region", { name: "Bands" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Add a band" })).toBeVisible();
    await expect(page.getByText("A role may only report to a role on a higher band.")).toBeVisible();

    const reader = await signedIn(other.key);
    await reader.goto(`/${scenario.slug}/teamos/`);
    const refused = await reader.evaluate(async (slug) => {
      const read = await fetch(`/api/teamos/workspaces/${slug}/settings/`, { credentials: "include" });
      const write = await fetch(`/api/teamos/workspaces/${slug}/settings/`, {
        method: "PATCH",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ open_task_limit: 3 }),
      });
      return { read: read.status, status: write.status, error: ((await write.json()) as { error: string }).error };
    }, scenario.slug);
    expect(refused).toEqual({
      read: 200,
      status: 403,
      error:
        "You may not change this workspace's settings: only an admin of the workspace, or a role that may manage the company set-up, changes them.",
    });
  } finally {
    const back = await change({ level_term: "Level", open_task_limit: 10 });
    expect(back.status).toBe(200);
  }
});
