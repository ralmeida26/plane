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
 * A call as another system makes it (teamos/docs/api.md): no session cookie, the key in X-API-Key. The key stays
 * in this test's memory: no assertion compares or prints it.
 */
async function send(page: Page, key: string, method: string, path: string, body?: object): Promise<Answer> {
  return page.evaluate(
    async ({ how, where, what, secret }) => {
      const headers: Record<string, string> = { "X-API-Key": secret };
      if (what) headers["Content-Type"] = "application/json";
      const init: RequestInit = { method: how, credentials: "omit", headers };
      if (what) init.body = JSON.stringify(what);
      const answer = await fetch(where, init);
      return {
        status: answer.status,
        body: ((await answer.json().catch(() => null)) ?? {}) as Record<string, unknown>,
      };
    },
    { how: method, where: path, what: body, secret: key }
  );
}

type Field = { key: string; label: string; text: string };

/**
 * Creating work items from another system with Plane's public API and a key (teamos/docs/api.md): the requests the
 * document shows, through the proxy, as a sender would send them. An admin makes a project whose default template
 * has a required text field and a choice. A member (the last in the company file, so not the one create-rules
 * changes) adds an access token through Plane's endpoint, as its page does. With the key: a request from outside
 * the project is refused (403), as are a required field left out (TEMPLATE_RULES) and a field the template does
 * not have (TEMPLATE_FIELD_INVALID); a full request makes the work item with its fields (201); the same external id
 * again is refused with the work item's id (409, also under /issues/); PATCH renames it and keeps the fields. The
 * key is deleted and gets 403 at once. The project is archived at the end.
 */
test("Another system creates work items with a key, through Plane's public API", async ({ scenario, signedIn }) => {
  const root = scenario.people.find((p) => p.plane_role === "admin");
  const sender = scenario.people.findLast((p) => p.plane_role === "member");
  if (!root || !sender) throw new Error(`${scenario.company.id} needs an admin and a member.`);
  const code = `P${Date.now().toString(36).slice(-5).toUpperCase()}`;
  const admin = await signedIn(root.key);
  await admin.goto(`/${scenario.slug}/teamos/`);
  const page = await signedIn(sender.key);
  await page.goto(`/${scenario.slug}/teamos/`);
  let projectId = "";
  let tokenId = "";

  try {
    const made = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/`, {
      name: `Api ${code}`,
      identifier: code,
      network: 2,
    });
    expect(made.status).toBe(201);
    projectId = made.body.id as string;
    const template = await call(
      admin,
      "POST",
      `/api/teamos/workspaces/${scenario.slug}/projects/${projectId}/templates/`,
      {
        name: "Website request",
        is_default: true,
        fields: [
          { label: `Workshop ${code}`, type: "text", required: true },
          { label: `Cover ${code}`, type: "choice", options: ["Motor", "Property"] },
        ],
      }
    );
    expect(template.status).toBe(201);
    const [workshop, cover] = (template.body.fields as Field[]).map((f) => f.key);
    expect(workshop).toBe(`workshop_${code.toLowerCase()}`);

    // The sender's key, from Plane's endpoint behind Profile settings › Personal Access Tokens.
    const token = await call(page, "POST", "/api/users/api-tokens/", {
      label: `Website form ${code}`,
      description: "An end-to-end scenario's sender",
      expired_at: null,
    });
    expect(token.status).toBe(201);
    tokenId = token.body.id as string;
    const key = token.body.token as string;
    expect(typeof key === "string" && key.length > 20).toBe(true);

    const v1 = `/api/v1/workspaces/${scenario.slug}/projects/${projectId}`;
    const request = {
      name: `Survey at Harbour Motors ${code}`,
      description_html: "<p>Sent by the website form.</p>",
      priority: "high",
      external_source: "website-form",
      external_id: `form-${code}`,
      teamos: { values: { [workshop]: "Harbour Motors", [cover]: "property" } },
    };

    // No key, and a wrong one: Plane's own refusals.
    const none = await page.evaluate(
      async (where) => (await fetch(where, { method: "POST", credentials: "omit" })).status,
      `${v1}/work-items/`
    );
    expect(none).toBe(401);
    const wrong = await send(page, "not-a-key", "POST", `${v1}/work-items/`, request);
    expect(wrong.status).toBe(403);
    expect(wrong.body.detail).toBe("Given API token is not valid");

    // Not yet a member of the project: Plane refuses.
    const outside = await send(page, key, "POST", `${v1}/work-items/`, request);
    expect(outside.status).toBe(403);
    expect(outside.body.detail).toBe("You do not have permission to perform this action.");
    const me = await call(page, "GET", "/api/users/me/");
    const joined = await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/members/`, {
      members: [{ member_id: me.body.id, role: 15 }],
    });
    expect(joined.status).toBe(201);

    // The template's rules and fields, with their reasons.
    const missing = await send(page, key, "POST", `${v1}/work-items/`, {
      ...request,
      teamos: { values: { [cover]: "Motor" } },
    });
    expect(missing.status).toBe(400);
    expect(missing.body.error_code).toBe("TEMPLATE_RULES");
    expect(missing.body.error).toBe(
      `Work item not created: the Api ${code} template "Website request" requires "Workshop ${code}". Fill it in ` +
        "the create form."
    );
    const unknown = await send(page, key, "POST", `${v1}/work-items/`, {
      ...request,
      teamos: { values: { [workshop]: "Harbour Motors", garage: "North" } },
    });
    expect(unknown.status).toBe(400);
    expect(unknown.body.error_code).toBe("TEMPLATE_FIELD_INVALID");
    expect(unknown.body.error).toBe(
      `The template "Website request" has no field "garage". Its fields are: ${workshop}, ${cover}.`
    );

    // The work item, with its fields, made by the key's person.
    const created = await send(page, key, "POST", `${v1}/work-items/`, request);
    expect(created.status).toBe(201);
    const itemId = created.body.id as string;
    expect(created.body.created_by).toBe(me.body.id);
    const fieldsUrl = `/api/teamos/workspaces/${scenario.slug}/projects/${projectId}/work-items/${itemId}/fields/`;
    const texts = async () => ((await call(page, "GET", fieldsUrl)).body.fields as Field[]).map((f) => f.text);
    expect(await texts()).toEqual(["Harbour Motors", "Property"]);

    // Sent again: refused, with the work item's id; /issues/ is the same endpoint.
    const again = await Promise.all(
      ["work-items", "issues"].map((path) => send(page, key, "POST", `${v1}/${path}/`, request))
    );
    for (const answer of again) {
      expect(answer.status).toBe(409);
      expect(answer.body).toEqual({
        error: "Issue with the same external id and external source already exists",
        id: itemId,
      });
    }

    // Changed afterwards with PATCH: Plane's fields; ours stay as they were.
    const renamed = await send(page, key, "PATCH", `${v1}/work-items/${itemId}/`, { name: `Renamed ${code}` });
    expect(renamed.status).toBe(200);
    expect(renamed.body.name).toBe(`Renamed ${code}`);
    expect(await texts()).toEqual(["Harbour Motors", "Property"]);

    // A deleted key is refused at once.
    expect((await call(page, "DELETE", `/api/users/api-tokens/${tokenId}/`)).status).toBe(204);
    tokenId = "";
    const deleted = await send(page, key, "POST", `${v1}/work-items/`, { ...request, external_id: `late-${code}` });
    expect(deleted.status).toBe(403);
    expect(deleted.body.detail).toBe("Given API token is not valid");
  } finally {
    if (tokenId) await call(page, "DELETE", `/api/users/api-tokens/${tokenId}/`);
    if (projectId) await call(admin, "POST", `/api/workspaces/${scenario.slug}/projects/${projectId}/archive/`);
  }
});
