import { expect, test } from "../fixtures";

/**
 * Invitations in Plane's Members settings: a pending one says when it expires, and "Resend invite" in its menu
 * replaces it with a new one, valid for 7 days again, whose earlier link no longer opens: its page says why. An expired invitation
 * cannot be made here (it takes 7 days); the backend tests cover it, and the job that removes it.
 */
test("A pending invitation says when it expires, and can be sent again", async ({ scenario, signedIn }) => {
  const email = `invited-${Date.now().toString(36)}@e2e.teamos.invalid`;
  const admin = await signedIn("admin");
  await admin.goto(`/${scenario.slug}/settings/members/`);
  const invited = await admin.evaluate(
    async ({ slug, address }) => {
      const answer = await fetch(`/api/workspaces/${slug}/invitations/`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ emails: [{ email: address, role: 15 }] }),
      });
      return answer.status;
    },
    { slug: scenario.slug, address: email }
  );
  expect(invited).toBe(200);
  const pending = () =>
    admin.evaluate(async (slug) => {
      const answer = await fetch(`/api/teamos/workspaces/${slug}/invitations/`, { credentials: "include" });
      return (await answer.json()) as { valid_days: number; invitations: { id: string; email: string }[] };
    }, scenario.slug);
  const before = (await pending()).invitations.find((row) => row.email === email);
  expect(before).toBeTruthy();

  await admin.reload();
  // The innermost row that holds the address: Plane's invitation row.
  const row = admin
    .locator("div.group")
    .filter({ has: admin.getByRole("heading", { name: email, exact: true }) })
    .last();
  await expect(row.getByText("Expires in 7 days")).toBeVisible();
  await expect(row.getByText("Pending")).toBeVisible();

  await row.getByRole("button", { name: "More actions" }).click();
  await admin.getByRole("menuitem", { name: "Resend invite" }).click();
  await expect(
    admin.getByText(
      `A new invitation was sent to ${email}, valid for 7 days. The link in the earlier email no longer works.`
    )
  ).toBeVisible();
  await expect(row.getByText("Expires in 7 days")).toBeVisible();

  const after = await pending();
  const renewed = after.invitations.filter((invitation) => invitation.email === email);
  expect(renewed).toHaveLength(1);
  expect(renewed[0].id).not.toBe(before!.id);
  const oldLink = await admin.evaluate(
    async ({ slug, id }) => (await fetch(`/api/workspaces/${slug}/invitations/${id}/join/`)).status,
    { slug: scenario.slug, id: before!.id }
  );
  expect(oldLink).toBe(404);
  // The page the earlier email's link opens says why it does not, where Plane says only that it does not.
  await admin.goto(`/workspace-invitations/?invitation_id=${before!.id}&slug=${scenario.slug}`);
  await expect(admin.getByText("This invitation link is not active anymore.")).toBeVisible();
  await expect(
    admin.getByText(
      "This invitation no longer exists: it was withdrawn, or sent again with a new link. Use the link in the " +
        "latest email you were sent, or ask an admin of the workspace to invite you again."
    )
  ).toBeVisible();

  // Somebody who is not an admin of the workspace sees no invitations, and is told why.
  const member = scenario.people.find((p) => p.plane_role === "member");
  if (!member) throw new Error(`${scenario.company.id} has no member.`);
  const page = await signedIn(member.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  const refused = await page.evaluate(async (slug) => {
    const answer = await fetch(`/api/teamos/workspaces/${slug}/invitations/`, { credentials: "include" });
    return { status: answer.status, error: ((await answer.json()) as { error: string }).error };
  }, scenario.slug);
  expect(refused).toEqual({
    status: 403,
    error: "Only an admin of the workspace sees its invitations and sends them again, as in Plane's Members settings.",
  });
});
