import { expect, test } from "../fixtures";

const locked = (error: string) => ({ status: 403, error, error_code: "INSTANCE_ADMIN_LOCKED" });

/**
 * The instance admin's place in the workspace, on Plane's Members settings: their row says "Instance admin" and has
 * no menu (no Leave), and Plane's member views refuse changing their role, removing them and their leaving, with the
 * reason. Another member's row keeps its menu. A second admin's view of the row is covered by the backend tests.
 */
test("The instance admin's role is locked, and they cannot leave or be removed", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.instance_admin);
  const member = scenario.people.find((p) => p.plane_role === "member");
  if (!root || !member) throw new Error(`${scenario.company.id} needs an instance admin and a member.`);
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/settings/members/`);

  const rootRow = admin.getByRole("row").filter({ hasText: root.email });
  await expect(rootRow.getByText("Instance admin")).toBeVisible();
  await expect(rootRow.getByRole("button", { name: "More actions" })).toHaveCount(0);
  const memberRow = admin.getByRole("row").filter({ hasText: member.email });
  await expect(memberRow.getByText(member.email)).toBeVisible();
  await expect(memberRow.getByText("Instance admin")).toHaveCount(0);
  await expect(memberRow.getByRole("button", { name: "More actions" })).toHaveCount(1);

  const answers = await admin.evaluate(
    async ({ slug, email }) => {
      const members = (await (await fetch(`/api/workspaces/${slug}/members/`, { credentials: "include" })).json()) as {
        id: string;
        member: { email: string };
      }[];
      const own = members.find((row) => row.member.email === email);
      if (!own) return null;
      const call = async (method: string, path: string, body?: object) => {
        const answer = await fetch(`/api/workspaces/${slug}/members/${path}`, {
          method,
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: body ? JSON.stringify(body) : undefined,
        });
        return { status: answer.status, ...((await answer.json()) as { error: string; error_code: string }) };
      };
      return {
        role: await call("PATCH", `${own.id}/`, { role: 15 }),
        remove: await call("DELETE", `${own.id}/`),
        leave: await call("POST", "leave/"),
      };
    },
    { slug: scenario.slug, email: root.email }
  );
  expect(answers).toEqual({
    role: locked("This member is the instance admin. The instance admin's role in a workspace cannot be changed."),
    remove: locked("This member is the instance admin. The instance admin cannot be removed from a workspace."),
    leave: locked("You are the instance admin. The instance admin cannot leave a workspace."),
  });
});
