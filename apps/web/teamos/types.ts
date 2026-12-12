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

/** The settings a level or a role sets itself. null: not set here (the level's value, or automatic). */
export type TTeamosSettings = {
  can_create_tickets: boolean | null;
  can_create_projects: boolean | null;
  can_assign: boolean | null;
  can_reassign: boolean | null;
  can_edit_chart: boolean | null;
  assign_scope: TTeamosAssignScope | null;
  visibility_scope: TTeamosVisibilityScope | null;
  /** With assign_scope "named": the departments, besides its own, a holder may assign to. */
  assign_departments: string[];
};

export type TTeamosSetting = keyof TTeamosSettings;

export type TTeamosChartPerson = { id: string; full_name: string };

/** One step of the company's ladder; rank 1 is the top. */
export type TTeamosLevel = {
  id: string;
  name: string;
  rank: number;
  role_count: number;
  settings: TTeamosSettings;
};

export type TTeamosDepartment = {
  id: string;
  name: string;
  lead_role_id: string | null;
  /** Who answers for the lead role today (its holder, its acting holder, or the holder above). */
  lead_person: TTeamosChartPerson | null;
  /** The department above: the department of the role the lead role reports to. */
  parent_id: string | null;
  /** The department names from the top down to this one. */
  path: string[];
  role_count: number;
  member_count: number;
};

export type TTeamosRole = {
  id: string;
  name: string;
  /** A short description of the job. */
  description: string;
  /** False once deactivated: those who hold it keep it, and nobody new is given it. */
  is_active: boolean;
  /** How many people hold it today. */
  member_count: number;
  department_id: string;
  level_id: string;
  reports_to_role_id: string | null;
  acting_person: TTeamosChartPerson | null;
  holders: TTeamosChartPerson[];
  /** Its department's lead role. */
  is_lead: boolean;
  /** Other roles report to it, or it leads a department. */
  leads_others: boolean;
  settings: TTeamosSettings;
  /** What a holder may do, and where each value comes from. */
  permissions: TTeamosPermissions;
  sources: Record<keyof TTeamosPermissions, TTeamosPermissionSource>;
};

/** GET /api/teamos/workspaces/<slug>/structure/: levels top first, departments and roles by name. */
export type TTeamosStructure = {
  can_edit: boolean;
  /** Why the signed-in person may not change it, or null when they may. */
  edit_refusal: string | null;
  levels: TTeamosLevel[];
  departments: TTeamosDepartment[];
  roles: TTeamosRole[];
  /** Who is in the chart today. */
  people: (TTeamosChartPerson & { role_id: string })[];
};

/** The answer to a change of the structure: the whole structure as it now is. */
export type TTeamosStructureChange = {
  structure: TTeamosStructure;
  /** The id of what was added. */
  id?: string;
  /** The levels a typed ladder added. */
  added?: string[];
  /** How many roles a merge or a split moved. */
  moved?: number;
};

/** Every refusal of our API has this shape (apps/api/plane/teamos/errors.py). */
export type TTeamosErrorBody = {
  error: string;
  code: string;
  rule?: string;
  fields?: Record<string, string>;
};
