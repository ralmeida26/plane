/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import useSWR from "swr";
import { API_BASE_URL } from "@plane/constants";

/** A department, with its path from the top ("Operations › Claims"). */
export type TPeopleDepartment = { id: string; name: string; path: string[] };

/** A level, 1 the top. */
export type TPeopleLevel = { id: string; name: string; rank: number };

/** A role a person can be given. */
export type TPeopleRole = {
  id: string;
  name: string;
  department: { id: string; name: string };
  level: { id: string; name: string; rank: number };
  reports_to_role_id: string | null;
};

/** GET /api/teamos/instances/people/ (apps/api/plane/teamos/instance.py). */
export type TInstancePeople = {
  workspaces: { slug: string; name: string }[];
  /** The workspace the rest is about: the one asked for, else the first by name; null when there is none. */
  workspace: string | null;
  valid_days: number;
  today: string | null;
  departments: TPeopleDepartment[];
  /** Top first. */
  levels: TPeopleLevel[];
  roles: TPeopleRole[];
  /** Why the instance admin may not invite and place people in this workspace, or null. */
  refusal: string | null;
};

/** The review: where the person lands and who their manager will be, before anything is saved or sent. */
export type TPersonReview = {
  role: { id: string; name: string } | null;
  level: { id: string; name: string } | null;
  department: { id: string; name: string; path: string[] } | null;
  reports_to_role: { id: string; name: string } | null;
  manager: { id: string; full_name: string; role: string } | null;
  notes: string[];
  starts_on: string | null;
  email: string;
  invitation: { email: string; access: string; valid_days: number } | null;
};

/** What the form sends: the org chart's own add, with the workspace and Plane's role for someone new. */
export type TInvitePerson = {
  workspace: string;
  email: string;
  invite_role: number;
  full_name: string;
  role_id: string | null;
  reports_to_role_id: string | null;
  start_date: string;
};

const PEOPLE_URL = `${API_BASE_URL}/api/teamos/instances/people/`;
const STRUCTURE_URL = `${API_BASE_URL}/api/teamos/instances/structure/`;

/**
 * Asks our API with God mode's own session (Plane reads it for an address with "instances" in it). A refusal is
 * thrown as an Error with the server's reason.
 */
async function call<T>(url: string, body?: unknown): Promise<T> {
  const response = await fetch(
    url,
    body === undefined
      ? { credentials: "include" }
      : {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
  );
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const said = data && typeof data === "object" && "error" in data ? data.error : null;
    throw new Error(typeof said === "string" && said ? said : `${response.status}: ${response.statusText}`);
  }
  return data as T;
}

/** The workspaces, and the chosen one's departments and roles; null asks for the first. */
export function useInstancePeople(workspace: string | null) {
  const url = workspace ? `${PEOPLE_URL}?workspace=${encodeURIComponent(workspace)}` : PEOPLE_URL;
  return useSWR(["TEAMOS_INSTANCE_PEOPLE", workspace], () => call<TInstancePeople>(url), {
    revalidateOnFocus: false,
  });
}

export async function reviewPerson(body: TInvitePerson): Promise<TPersonReview> {
  return (await call<{ review: TPersonReview }>(`${PEOPLE_URL}?review=1`, body)).review;
}

/** Sends the invitation and adds them to the chart, in one save. */
export async function invitePerson(body: TInvitePerson): Promise<void> {
  await call(PEOPLE_URL, body);
}

/** Adds a department to the workspace (the Structure page's own add); answers its id. */
export async function addDepartment(body: { workspace: string; name: string }): Promise<string> {
  return (await call<{ id: string }>(`${STRUCTURE_URL}departments/`, body)).id;
}

/** Adds a level; position 1 is the top, and the bottom when left out. Answers its id. */
export async function addLevel(body: { workspace: string; name: string; position?: number }): Promise<string> {
  return (await call<{ id: string }>(`${STRUCTURE_URL}levels/`, body)).id;
}

/** Adds a role; reports_to_role_id is the role above it in the role map. A department's first role leads it. */
export async function addRole(body: {
  workspace: string;
  name: string;
  department_id: string;
  level_id: string;
  reports_to_role_id: string | null;
}): Promise<string> {
  return (await call<{ id: string }>(`${STRUCTURE_URL}roles/`, body)).id;
}
