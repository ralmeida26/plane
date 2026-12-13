import { expect, test } from "../fixtures";

/**
 * Sign-up by invitation only and sign-in by unique code: God mode › Authentication as a TeamOS installation
 * starts, and Plane's email step, which refuses an address nobody invited with the reason (shown in the banner of
 * Plane's sign-in and sign-up pages) and lets an invited address and a member go on. Only the claims company plays
 * it: the settings are the installation's, and Plane allows each address ten sign-in requests a minute.
 */
test("Sign-up is by invitation only, and sign-in by unique code", async ({ browser, baseURL, scenario, signedIn }) => {
  test.skip(
    scenario.company.id !== "claims",
    "the sign-in settings belong to the whole installation: one company plays it"
  );
  const run = Date.now().toString(36);
  const stranger = `stranger-${run}@e2e.teamos.invalid`;
  const invited = `invited-${run}@e2e.teamos.invalid`;
  const member = scenario.people.find((p) => p.plane_role === "member");
  if (!member) throw new Error(`${scenario.company.id} has no member.`);

  const god = await signedIn("admin", "god-mode");
  await god.goto("/god-mode/authentication/");
  await expect(god.getByRole("switch", { name: "Allow anyone to sign up even without an invite" })).not.toBeChecked();
  await expect(god.getByRole("switch", { name: "Enable login with email codes" })).toBeChecked();
  await expect(god.getByRole("switch", { name: "Enable login with passwords" })).not.toBeChecked();

  // An admin of the workspace invites one address, in Plane's Members settings.
  const admin = await signedIn("admin");
  await admin.goto(`/${scenario.slug}/teamos/`);
  const invitation = await admin.evaluate(
    async ({ slug, email }) => {
      const answer = await fetch(`/api/workspaces/${slug}/invitations/`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ emails: [{ email, role: 15 }] }),
      });
      return answer.status;
    },
    { slug: scenario.slug, email: invited }
  );
  expect(invitation).toBe(200);

  const context = await browser.newContext({ baseURL });
  try {
    const page = await context.newPage();
    await page.goto("/");
    const check = (email: string) =>
      page.evaluate(async (address) => {
        const answer = await fetch("/auth/email-check/", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: address }),
        });
        return { status: answer.status, body: await answer.json() };
      }, email);

    expect(await check(stranger)).toEqual({
      status: 400,
      body: {
        error_code: 5015,
        error_message: "SIGNUP_DISABLED",
        email: stranger,
        error: `${stranger} has not been invited. New accounts are created by invitation only: ask an admin of the workspace to invite this address, then sign up with it.`,
        reason_code: "INVITATION_REQUIRED",
      },
    });
    expect(await check(invited)).toMatchObject({ status: 200, body: { existing: false } });
    expect(await check(member.email)).toMatchObject({ status: 200, body: { existing: true } });

    // Plane's sign-in and sign-up pages stay on the email step, and their banner gives the reason, not Plane's
    // "Sign up disabled. Please contact your administrator."
    const reason = `${stranger} has not been invited. New accounts are created by invitation only: ask an admin of the workspace to invite this address, then sign up with it.`;
    for (const path of ["/", "/sign-up/"]) {
      await page.goto(path);
      const email = page.getByRole("textbox", { name: "Email" });
      await email.fill(stranger);
      await page.getByRole("button", { name: "Continue" }).click();
      await expect(page.getByText(reason)).toBeVisible();
      await expect(page.getByText("Sign up disabled. Please contact your administrator.")).toHaveCount(0);
      await expect(email).toHaveValue(stranger);
    }
  } finally {
    await context.close();
  }
});
