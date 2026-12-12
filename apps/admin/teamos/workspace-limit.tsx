/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { ReactNode } from "react";
import Link from "next/link";
import useSWR from "swr";
import { API_BASE_URL } from "@plane/constants";

/** GET and PATCH /api/teamos/instances/settings/ (apps/api/plane/teamos/instance.py). */
export type TTeamosInstanceSettings = {
  /** How many workspaces the installation may hold; 0 for no limit. */
  workspace_limit: number;
  /** How many it holds now. */
  workspaces: number;
  /** No more may be created. */
  reached: boolean;
  /** Why not, when reached. */
  message: string | null;
};

export const TEAMOS_INSTANCE_SETTINGS = "TEAMOS_INSTANCE_SETTINGS";
const SETTINGS_URL = `${API_BASE_URL}/api/teamos/instances/settings/`;

/**
 * Asks our API with God mode's own session (Plane reads it for an address with "instances" in it). A
 * refusal is thrown as an Error with the server's reason.
 */
async function call(method: "GET" | "PATCH", body?: object): Promise<TTeamosInstanceSettings> {
  const response = await fetch(
    SETTINGS_URL,
    method === "GET"
      ? { method, credentials: "include" }
      : { method, credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
  );
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const said = data && typeof data === "object" && "error" in data ? data.error : null;
    throw new Error(typeof said === "string" && said ? said : `${response.status}: ${response.statusText}`);
  }
  return data as TTeamosInstanceSettings;
}

export const readInstanceSettings = () => call("GET");

export const saveInstanceSettings = (changes: Partial<Pick<TTeamosInstanceSettings, "workspace_limit">> | object) =>
  call("PATCH", changes);

/** The workspace limit and where the installation stands, read once per page (SWR). */
export function useTeamosWorkspaceLimit() {
  const { data } = useSWR(TEAMOS_INSTANCE_SETTINGS, readInstanceSettings, { revalidateOnFocus: false });
  return data;
}

/** On God mode's Workspaces page: why no workspace can be created, once the limit is reached. */
export function TeamosWorkspaceLimitNote() {
  const limit = useTeamosWorkspaceLimit();
  if (!limit?.reached) return null;
  return (
    <p
      role="status"
      className="rounded-lg border border-subtle bg-layer-2 px-4 py-3 text-body-sm-regular text-secondary"
    >
      {limit.message}{" "}
      <Link href="/teamos" className="text-accent-primary hover:underline">
        Change the limit in TeamOS settings.
      </Link>
    </p>
  );
}

/** God mode's Create workspace page: the form while there is room, else why not. */
export function TeamosWorkspaceLimitGate({ children }: { children: ReactNode }) {
  const limit = useTeamosWorkspaceLimit();
  return limit?.reached ? <TeamosWorkspaceLimitNote /> : <>{children}</>;
}
