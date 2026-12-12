/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/** The answers of /api/teamos/, as apps/api/plane/teamos/ writes them. */

export type TTeamosPlaneRole = "admin" | "member" | "guest";
export type TTeamosAssignScope = "own" | "named" | "any";
export type TTeamosVisibilityScope = "self" | "own" | "below" | "all";
/** Where a permission comes from: the person's role, their level, the rules for everyone, or Plane. */
export type TTeamosPermissionSource = "role" | "level" | "auto" | "admin" | "not_in_chart";

export type TTeamosPermissions = {
  can_create_tickets: boolean;
  can_create_projects: boolean;
  can_assign: boolean;
  can_reassign: boolean;
  can_edit_chart: boolean;
  assign_scope: TTeamosAssignScope;
  assign_departments: string[];
  visibility_scope: TTeamosVisibilityScope;
};

export type TTeamosPermission =
  | "can_create_tickets"
  | "can_create_projects"
  | "can_assign"
  | "can_reassign"
  | "can_edit_chart";

/** GET /api/teamos/workspaces/<slug>/me/: what the signed-in person may do in a workspace. */
export type TTeamosAccess = {
  plane_role: TTeamosPlaneRole;
  person: {
    id: string;
    full_name: string;
    role: { id: string; name: string };
    department: { id: string; name: string } | null;
  } | null;
  permissions: TTeamosPermissions;
  sources: Record<keyof TTeamosPermissions, TTeamosPermissionSource>;
  /** null: every department. */
  visible_departments: string[] | null;
  /** null: any department. */
  assignable_departments: string[] | null;
};

/** Every refusal of our API has this shape (apps/api/plane/teamos/errors.py). */
export type TTeamosErrorBody = {
  error: string;
  code: string;
  rule?: string;
  fields?: Record<string, string>;
};
