/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { ReactNode } from "react";
import useSWR from "swr";
import { API_BASE_URL } from "@plane/constants";

/** GET /api/teamos/instances/workspace-limit/ (apps/api/plane/teamos/instance.py). */
export type TTeamosWorkspaceLimit = {
  /** How many workspaces the installation may hold; 0 for no limit. */
  workspace_limit: number;
  /** How many it holds now. */
  workspaces: number;
  /** No more may be created. */
  reached: boolean;
  /** Why not, when reached. */
  message: string | null;
};

const TEAMOS_WORKSPACE_LIMIT = "TEAMOS_WORKSPACE_LIMIT";
const LIMIT_URL = `${API_BASE_URL}/api/teamos/instances/workspace-limit/`;

/**
 * Asks our API with God mode's own session (Plane reads it for an address with "instances" in it). A
 * refusal is thrown as an Error with the server's reason.
 */
async function readWorkspaceLimit(): Promise<TTeamosWorkspaceLimit> {
  const response = await fetch(LIMIT_URL, { credentials: "include" });
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const said = data && typeof data === "object" && "error" in data ? data.error : null;
    throw new Error(typeof said === "string" && said ? said : `${response.status}: ${response.statusText}`);
  }
  return data as TTeamosWorkspaceLimit;
}

/** The workspace limit and where the installation stands, read once per page (SWR). */
export function useTeamosWorkspaceLimit() {
  const { data } = useSWR(TEAMOS_WORKSPACE_LIMIT, readWorkspaceLimit, { revalidateOnFocus: false });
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
      {limit.message}
    </p>
  );
}

/** God mode's Create workspace page: the form while there is room, else why not. */
export function TeamosWorkspaceLimitGate({ children }: { children: ReactNode }) {
  const limit = useTeamosWorkspaceLimit();
  return limit?.reached ? <TeamosWorkspaceLimitNote /> : <>{children}</>;
}
