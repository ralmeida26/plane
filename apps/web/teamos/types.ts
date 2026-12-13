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
/** The company's word for a step of the ladder, from its settings ("Level" when it set none). */
export type TTeamosTerms = { level: string; levels: string };

export type TTeamosStructure = {
  can_edit: boolean;
  /** The instance admin or a workspace admin: may give people a role, not change the structure. */
  can_assign: boolean;
  /** What the company calls a level: the Structure page's labels use it. */
  terms: TTeamosTerms;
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

/** Whether a person is in the chart today, is due to start, or has left. */
export type TTeamosPersonStatus = "active" | "upcoming" | "left";

type TTeamosNamed = { id: string; name: string };

/** A person as a list or a card shows them. image_url is their Plane login's profile picture. */
export type TTeamosPersonCard = {
  id: string;
  full_name: string;
  status: TTeamosPersonStatus;
  role: TTeamosNamed | null;
  department: TTeamosNamed | null;
  image_url: string | null;
};

/** A person with everything their profile shows. */
export type TTeamosPerson = TTeamosPersonCard & {
  level: TTeamosNamed | null;
  /** The role they report to: their own, else what the role map says. */
  reporting_role: TTeamosNamed | null;
  /** Their own reporting role, only when it differs from the role map. */
  reports_to_role_id: string | null;
  manager: TTeamosPersonCard | null;
  start_date: string;
  end_date: string | null;
  /** Shown to whoever may edit the chart, and to the person themself; otherwise null. */
  email: string | null;
  /** The name of their Plane login, when it is linked and a member of the workspace. */
  login: string | null;
  /**
   * linked: their login is a member of the workspace; gone: it is no longer one; waiting: the member who
   * joins with their email is linked to them; none: no login, and none is linked by email.
   */
  login_state: TTeamosLoginState;
  /** For whoever may edit the chart; otherwise null. */
  user_id: string | null;
  /** For whoever may edit the chart: false once a login was taken off by hand. */
  link_by_email: boolean | null;
};

export type TTeamosLoginState = "linked" | "gone" | "waiting" | "none";

/** An invitation to the workspace that nobody in the chart has the email of. */
export type TTeamosInvitation = { email: string; sent_at: string };

/** A role as the add and edit forms offer it. */
export type TTeamosPeopleRole = {
  id: string;
  name: string;
  department: TTeamosNamed;
  level: TTeamosNamed & { rank: number };
  reports_to_role_id: string | null;
  /** False once deactivated: those who hold it keep it, and nobody new is given it. */
  is_active: boolean;
};

/** A member of the workspace who is not in the chart yet: a parked login. */
export type TTeamosCandidate = { user_id: string; name: string; email: string; image_url: string | null };

/** GET …/people/: the people in the chart; roles and can_be_added only for whoever may edit it. */
export type TTeamosPeople = {
  can_edit: boolean;
  edit_refusal: string | null;
  today: string;
  /** The reader's own person, in the chart or not yet; null for a login outside it. */
  me_id: string | null;
  people: TTeamosPerson[];
  roles?: TTeamosPeopleRole[];
  can_be_added?: TTeamosCandidate[];
  /** For an editor: people invited to the workspace who are not in the chart, newest first. */
  invited?: TTeamosInvitation[];
  /** For an editor: the role changes waiting for their day. */
  planned_moves?: (TTeamosPlannedMove & { full_name: string })[];
};

/** GET …/people/<id>/: a profile. */
export type TTeamosProfile = {
  can_edit: boolean;
  person: TTeamosPerson;
  department_path: string[];
  reports: TTeamosPersonCard[];
  team: TTeamosPersonCard[];
  /** For the person, whoever is above them, and editors; otherwise null. Newest first. */
  history: TTeamosHistoryEntry[] | null;
  planned_move: TTeamosPlannedMove | null;
};

/** A role change waiting for its day; the scheduled job makes it then. */
export type TTeamosPlannedMove = {
  id: string;
  person_id: string;
  role_name: string | null;
  department_name: string | null;
  effective_date: string;
};

/** A line of a person's history. */
export type TTeamosHistoryEntry = {
  id: string;
  kind: "join" | "move" | "leave" | "return";
  /** "Joined", "Role change", "Leaves", "Returned" */
  change: string;
  role_name: string | null;
  department_name: string | null;
  effective_date: string;
  state: "done" | "planned" | "cancelled";
  /** Who made the change, or "System". */
  changed_by: string;
};

/** The review step: where a person lands and who their manager will be, before anything is saved. */
export type TTeamosPersonReview = {
  /** null for someone whose role has been retired since they left. */
  role: TTeamosNamed | null;
  level: TTeamosNamed | null;
  department: (TTeamosNamed & { path: string[] }) | null;
  reports_to_role: TTeamosNamed | null;
  default_reports_to_role_id: string | null;
  manager: { id: string; full_name: string; role: string } | null;
  notes: string[];
  /** Adding: the day they join the chart, when it is after today. */
  starts_on?: string | null;
  /** Adding: their email, and the name of the login linked now (null: linked when they join). */
  email?: string;
  login?: string | null;
  /** Changing: whether their role or reporting role changes. */
  moving?: boolean;
  /** Changing: the day a move takes effect, and whether that is today (or earlier). */
  effective_date?: string;
  applies_now?: boolean;
  /** Changing: their end date as it would be. */
  end_date?: string | null;
};

/** Every refusal of our API has this shape (apps/api/plane/teamos/errors.py). */
export type TTeamosErrorBody = {
  error: string;
  code: string;
  rule?: string;
  fields?: Record<string, string>;
  /** Over the open task limit: the same request with confirm: true goes ahead. */
  needs_confirm?: boolean;
  /** Moving a deadline: the same request with a reason goes ahead. */
  needs_reason?: boolean;
};

/** A person on My chart: in the chart today. */
export type TTeamosChartCard = TTeamosPersonCard & {
  level: { id: string; name: string; rank: number | null };
  /** Who they report to today; null at the top of the chart. */
  manager_id: string | null;
};

/** A department on My chart: its path from the top, and who leads it today. */
export type TTeamosChartDepartment = { id: string; name: string; path: string[]; lead_person_id: string | null };

/** GET …/chart/: the org chart of today, and the reader's own place in it (null when they are not in it). */
export type TTeamosChart = {
  today: string;
  can_edit: boolean;
  me_id: string | null;
  people: TTeamosChartCard[];
  departments: TTeamosChartDepartment[];
};

/** A row of the audit trail (GET …/audit/), newest first. */
export type TTeamosAuditEntry = {
  id: string;
  at: string;
  /** Who made the change; "System" for TeamOS itself. */
  actor: { id: string | null; name: string };
  area: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  summary: string;
  before: unknown;
  after: unknown;
  /** "plane": a row of Plane's history of the Tasks project's work items, with the work item's key. */
  source: "teamos" | "plane";
  key: string | null;
};

/** A page of the audit trail; next_before reads the page below it, and is null on the last. */
export type TTeamosAuditPage = { entries: TTeamosAuditEntry[]; next_before: string | null };

/** An invitation of the workspace (GET …/invitations/): when it was sent, and when it expires. */
export type TTeamosPendingInvitation = {
  id: string;
  email: string;
  role: number;
  sent_at: string;
  expires_at: string;
  expired: boolean;
};

/** GET …/invitations/: the workspace's invitations, newest first, and how many days one is valid for. */
export type TTeamosInvitations = { valid_days: number; invitations: TTeamosPendingInvitation[] };

/** POST …/invitations/<id>/resend/: the new invitation, and what to tell the admin. */
export type TTeamosResentInvitation = {
  invitation: TTeamosPendingInvitation;
  valid_days: number;
  message: string;
};

/** GET …/instance-admins/: the members who are instance admins, whose place in the workspace is locked. */
export type TTeamosInstanceAdmins = { user_ids: string[]; is_super_user?: boolean };

/** GET /api/teamos/workspaces/<slug>/designations/: each member's role in the chart (apps/api/plane/teamos/designations.py). */
export type TTeamosDesignations = {
  can_assign: boolean;
  assign_refusal: string | null;
  roles: { id: string; name: string; department_name: string; is_active: boolean; member_count: number }[];
  /** By user id: the member's role today. A member who is not in the chart today is not here. */
  members: Record<string, { person_id: string; role_id: string; role_name: string; department_name: string }>;
};

/** A member brought back by Reactivate (apps/api/plane/teamos/members.py). */
export type TTeamosReactivated = { id: string; member_id: string; role: number; is_active: boolean };

/** A field a work item template asks for: one of the workspace's fields, required or not. */
export type TTeamosTemplateField = {
  field_id: string;
  key: string;
  label: string;
  type: "text" | "number" | "date" | "datetime" | "choice";
  required: boolean;
  options: { id: string; label: string }[];
};

/** A role of the org chart with who holds it today, for a template's assignee rule. */
export type TTeamosTemplateRole = {
  id: string;
  name: string;
  department: string | null;
  holders: { user_id: string | null; name: string; in_project: boolean }[];
};

/** A work item template of a project (apps/api/plane/teamos/work_item_templates.py). */
export type TTeamosTemplate = {
  id: string;
  project_id: string;
  name: string;
  about: string | null;
  is_default: boolean;
  title: string | null;
  description_html: string | null;
  state_id: string | null;
  priority: string | null;
  label_ids: string[];
  assignee_ids: string[];
  assignee_required: boolean;
  assignee_role_ids: string[];
  assignee_roles: TTeamosTemplateRole[];
  /** The user ids its role rule lets be assigned; null means anyone. */
  assignee_allowed: string[] | null;
  fields: TTeamosTemplateField[];
  created_at: string;
  updated_at: string;
  updated_by_name: string | null;
};

/** GET …/projects/<id>/templates/: the project's templates, and what they may choose from. */
export type TTeamosTemplates = {
  project: { id: string; name: string; identifier: string };
  can_edit: boolean;
  templates: TTeamosTemplate[];
  options: {
    states: { id: string; name: string; group: string; color: string; is_default: boolean }[];
    labels: { id: string; name: string; color: string }[];
    people: { id: string; name: string; display_name: string; role: number }[];
    roles: TTeamosTemplateRole[];
    fields: TTeamosWorkspaceField[];
  };
  field_types: Record<TTeamosTemplateField["type"], string>;
};

/** Where each part of a work item is in a hook's sender's JSON: "{alert.title}"; fields by the template's keys. */
export type TTeamosHookMapping = Partial<Record<TTeamosHookTarget, string>> & { fields?: Record<string, string> };

export type TTeamosHookTarget =
  | "name"
  | "description"
  | "priority"
  | "start_date"
  | "target_date"
  | "assignees"
  | "state"
  | "external_id";

export type TTeamosDeliveryResult = "created" | "updated" | "refused" | "ignored";

/** What a hook's record may do: make or update, only make, only update (a clock-out). */
export type TTeamosHookMode = "upsert" | "create" | "update";

/** How a hook reads its source: JSON as sent, or Notion's pages (apps/api/plane/teamos/intake_sources.py). */
export type TTeamosHookAdapter = "json" | "notion";

/** A sender that signs its body instead of sending the bearer secret. */
export type TTeamosHookSignature = { header: string; prefix: string; encoding: "hex" | "base64" };

/** What a hook pulls on a schedule: a Notion database, or any JSON API. */
export type TTeamosHookPull =
  | { database_id: string; every_minutes: number; enabled: boolean }
  | {
      url: string;
      method: "GET" | "POST";
      body: Record<string, unknown> | null;
      records_path: string | null;
      cursor_path: string | null;
      cursor_param: string | null;
      every_minutes: number;
      enabled: boolean;
    };

/** An inbound webhook of a project (apps/api/plane/teamos/intake_hooks.py). Its secret is never in it. */
export type TTeamosHook = {
  id: string;
  name: string;
  about: string | null;
  template: { id: string; name: string } | null;
  template_removed: boolean;
  mapping: TTeamosHookMapping;
  paused: boolean;
  mode: TTeamosHookMode;
  /** Hooks of the project with the same match key find each other's work items by external id. */
  match_key: string | null;
  adapter: TTeamosHookAdapter;
  records_path: string | null;
  /** Empty: the bearer secret. */
  signature: TTeamosHookSignature | Record<string, never>;
  has_signing_key: boolean;
  has_credentials: boolean;
  /** Notion's token for a new subscription, to paste into Notion; cleared with pending_verification: null. */
  pending_verification_token: string | null;
  /** Empty: the hook does not pull. */
  pull: TTeamosHookPull | Record<string, never>;
  pulled_at: string | null;
  pull_error: string | null;
  pull_since: string | null;
  /** Where another system sends its deliveries. */
  url: string;
  /** The secret's last four characters. */
  secret_hint: string;
  secret_made_at: string;
  created_by_name: string | null;
  updated_by_name: string | null;
  created_at: string;
  updated_at: string;
  last_delivery: { created_at: string; result: TTeamosDeliveryResult; status: number } | null;
};

/** GET …/projects/<id>/hooks/: the project's hooks, and what a hook's form offers. */
export type TTeamosHooks = {
  project: { id: string; name: string; identifier: string };
  hooks: TTeamosHook[];
  templates: {
    id: string;
    name: string;
    is_default: boolean;
    title: string | null;
    fields: { key: string; label: string; type: string; required: boolean }[];
  }[];
  targets: { key: TTeamosHookTarget; label: string }[];
  modes: { key: TTeamosHookMode; label: string }[];
  adapters: { key: TTeamosHookAdapter; label: string }[];
  limits: {
    rate: string;
    max_delivery_bytes: number;
    max_hooks: number;
    max_records: number;
    pull_every_minutes: [number, number];
  };
};

/** What a hook's form sends. */
export type TTeamosHookInput = {
  name?: string;
  about?: string | null;
  template_id?: string | null;
  mapping?: TTeamosHookMapping;
  paused?: boolean;
  mode?: TTeamosHookMode;
  match_key?: string | null;
  adapter?: TTeamosHookAdapter;
  records_path?: string | null;
  signature?: Partial<TTeamosHookSignature> | Record<string, never>;
  /** Write-only: "" or null removes it. */
  signing_key?: string | null;
  /** Write-only: {token} for Notion, {header, value} for a JSON API; null removes them. */
  credentials?: { token: string } | { header: string; value: string } | null;
  pull?: Partial<TTeamosHookPull> | Record<string, never>;
  pending_verification?: null;
};

/** POST …/hooks/<id>/pull/: what one pull did. */
export type TTeamosHookPullResult = {
  counts: Record<TTeamosDeliveryResult, number>;
  pages: number;
  error: string | null;
};

/** A hook with its secret: the answer that adds one or makes a new secret, the only time the secret is shown. */
export type TTeamosHookWithSecret = { hook: TTeamosHook; secret: string };

/** A delivery in a hook's log, with its result; a refused one has the reason the sender got. */
export type TTeamosDelivery = {
  id: string;
  at: string;
  channel: "push" | "pull";
  status: number;
  result: TTeamosDeliveryResult;
  code: string | null;
  reason: string | null;
  work_item: { id: string; key: string; name: string; url: string; gone: "deleted" | "archived" | null } | null;
  external_id: string | null;
  sender: string | null;
  size: number;
  body_kept: boolean;
};

/** GET …/hooks/<id>/deliveries/: a page of the log, newest first. */
export type TTeamosDeliveries = {
  deliveries: TTeamosDelivery[];
  more: boolean;
  counts: Record<TTeamosDeliveryResult, number>;
};

/** GET …/hooks/<id>/deliveries/<delivery_id>/: one delivery, with what was sent when it was kept. */
export type TTeamosDeliveryDetail = TTeamosDelivery & { body: string | null; body_note: string | null };

/** One of the workspace's fields, which templates, task types and intake templates use (company_fields.py). */
export type TTeamosWorkspaceField = {
  id: string;
  key: string;
  label: string;
  type: TTeamosTemplateField["type"];
  options: { id: string; label: string }[];
};

/** A field as an editor sends it: one of the workspace's (field_id), or a new one (label, type, options). */
export type TTeamosTemplateFieldInput = {
  field_id?: string;
  label?: string;
  type?: string;
  options?: string[];
  required: boolean;
};

/** What a template editor sends: a field is one of the workspace's (field_id) or a new one (label, type, options). */
export type TTeamosTemplateInput = {
  name: string;
  about: string | null;
  is_default: boolean;
  title: string | null;
  description_html: string | null;
  state_id: string | null;
  priority: string | null;
  label_ids: string[];
  assignee_ids: string[];
  assignee_required: boolean;
  assignee_role_ids: string[];
  fields: TTeamosTemplateFieldInput[];
};

/** A template field of a work item, with its value (apps/api/plane/teamos/work_items.py, field_values.py). */
export type TTeamosWorkItemField = {
  field_id: string;
  key: string;
  label: string;
  type: "text" | "number" | "date" | "datetime" | "choice" | "person" | "checkbox";
  options: { id: string; label: string }[];
  /** What a form sends back: text, a number or date as text, an option's or a person's id, true or false. */
  value: string | boolean | null;
  /** The value as a person reads it; empty when the field has none. */
  text: string;
};

/** What Plane's create request carries for a new work item's template fields ("teamos" in its body). */
export type TTeamosCreateFields = {
  template_id: string | null;
  values: Record<string, string>;
};

/** A state of the Tasks project, by Plane's state group (apps/api/plane/teamos/task_board.py). */
export type TTeamosTaskState = {
  id: string;
  name: string;
  group: "backlog" | "unstarted" | "started" | "completed" | "cancelled";
  color?: string;
};

/** A task type or an intake template as the Tasks page fills them in. */
export type TTeamosTaskTypeChoice = {
  id: string;
  name: string;
  description: string | null;
  default_department_id: string | null;
  default_priority: string | null;
  turnaround_days: number | null;
  fields: TTeamosTemplateField[];
};

export type TTeamosIntakeChoice = {
  id: string;
  name: string;
  description: string | null;
  title_pattern: string;
  fields: TTeamosTemplateField[];
  first_types: { id: string; name: string }[];
};

/** Someone in the org chart with a login, as the Tasks page offers them as an owner. */
export type TTeamosTaskPerson = {
  person_id: string;
  user_id: string;
  name: string;
  role_name: string;
  department_id: string;
  open_tasks: number;
  in_project: boolean;
};

/** GET …/tasks/meta/: what the Tasks page needs. */
export type TTeamosTasksMeta = {
  ready: boolean;
  project: { id: string; name: string; identifier: string; missing: string[] } | null;
  states: TTeamosTaskState[];
  priorities: string[];
  open_limit: number;
  today: string;
  types: TTeamosTaskTypeChoice[];
  templates: TTeamosIntakeChoice[];
  departments: { id: string; name: string; path: string; lead_user_id: string | null }[];
  people: TTeamosTaskPerson[];
  me: {
    user_id: string;
    person_id: string | null;
    department_id: string | null;
    is_admin: boolean;
    can_create: boolean;
    can_assign: boolean;
    can_reassign: boolean;
    visible_department_ids: string[] | null;
    assignable_department_ids: string[] | null;
  };
};

/** One notification of the TeamOS inbox (notify.as_dict). link: the work item's page, or a page of ours. */
export type TTeamosNotification = {
  id: string;
  kind: string;
  kind_label: string;
  title: string;
  body: string | null;
  task_key: string | null;
  link: string | null;
  channel: TTeamosChannel;
  created_at: string;
  read_at: string | null;
};

/** GET notifications/: the newest first, and how many are unread. */
export type TTeamosInbox = { unread: number; notifications: TTeamosNotification[] };

export type TTeamosChannel = "in_app" | "email" | "both";

/** GET and PATCH notifications/prefs/: the channel, the kinds switched off, and the form's words. */
export type TTeamosNotificationPrefs = {
  channel: TTeamosChannel;
  muted: string[];
  channels: { key: TTeamosChannel; label: string }[];
  email_note: string;
  kinds: { key: string; label: string; help: string; on: boolean }[];
};

/** What "Run the rules now" did (task_rules.run_now): each job's count or "failed: …", in words. */
export type TTeamosRulesRun = {
  ran: Record<string, number | string>;
  summary: string;
  failed: string[];
};

/** A task in a list (task_scope.rows, with what the caller may do with it). */
export type TTeamosTaskRow = {
  id: string;
  key: string;
  name: string;
  state: TTeamosTaskState;
  open: boolean;
  owner_user_id: string | null;
  owner_name: string | null;
  created_by_id: string | null;
  department_id: string | null;
  department_name: string | null;
  type_id: string | null;
  type_name: string | null;
  priority: string;
  start_date: string | null;
  deadline: string | null;
  parent_id: string | null;
  parent?: { id: string; key: string; name: string; can_open: boolean } | null;
  is_parent: boolean;
  origin: string;
  moved: boolean;
  archived: boolean;
  overdue: boolean;
  can_edit: boolean;
  can_take: boolean;
};

export type TTeamosTaskView = "mine" | "team" | "created" | "waiting" | "all";

/** GET …/tasks/?view=: a list, and for the department queue its people. */
export type TTeamosTaskList = {
  view: TTeamosTaskView;
  department_id: string | null;
  tasks: TTeamosTaskRow[];
  department?: { id: string; name: string };
  lead_user_id?: string | null;
  members?: TTeamosTaskPerson[];
  can_run_queue?: boolean;
};

export type TTeamosTaskLink = {
  id: string;
  key: string;
  name: string;
  state: TTeamosTaskState;
  owner_name: string | null;
  deadline: string | null;
  is_parent: boolean;
  archived: boolean;
  can_open: boolean;
};

/** GET …/tasks/<id>/: one task. */
export type TTeamosTaskDetail = {
  task: TTeamosTaskRow & {
    owner: { user_id: string; name: string } | null;
    type: { id: string; name: string } | null;
    department: { id: string; name: string } | null;
    values: TTeamosWorkItemField[];
  };
  description: string;
  can_edit: boolean;
  can_take: boolean;
  can_run_queue: boolean;
  parent: TTeamosTaskLink | null;
  tasks: TTeamosTaskLink[];
  comments: { id: string; text: string; at: string; actor_name: string }[];
  plane_url: string;
};

/** What a person sends to make a task (work_tasks.py). */
export type TTeamosTaskInput = {
  name: string;
  description?: string;
  type_id?: string | null;
  owner_user_id?: string | null;
  department_id?: string | null;
  priority?: string;
  start_date?: string | null;
  deadline?: string | null;
  values?: Record<string, string>;
  confirm?: boolean;
};

/** A change from the Tasks page (task_board.change). */
export type TTeamosTaskChange = Partial<{
  name: string;
  description: string;
  priority: string;
  start_date: string | null;
  deadline: string | null;
  deadline_reason: string;
  state_id: string;
  owner_user_id: string | null;
  handover_note: string;
  department_id: string;
  confirm: boolean;
}>;

/** A person's saved filter (tickets.py): the Tasks page's settings, by name. */
export type TTeamosSavedFilter = {
  id: string;
  name: string;
  filter: Record<string, string>;
  pinned: boolean;
};

/** POST …/tasks/bulk-reassign/: what moved, or with dry_run what would. */
export type TTeamosBulkReassign = {
  from_name: string;
  to_name: string | null;
  tasks: { id: string; key: string; name: string; state: TTeamosTaskState; department_name: string | null }[];
  skipped: { id: string; key: string; name: string; reason: string }[];
  moved: number;
};

// ---- the Admin page ---------------------------------------------------------------------------------------
/** GET …/admin/setup/ (admin.py): is the workspace ready for tasks. */
export type TTeamosAdminSetup = {
  project: { id: string; name: string; identifier: string; missing: string[] } | null;
  /** An admin of the workspace: picks the Tasks project. */
  can_pick: boolean;
  states: { ready: boolean; missing: string[] };
  people: { in_chart: number; members: number; not_members: string[]; without_login: string[] };
  /** The jobs "Run the rules now" runs. */
  rules: string[];
};

/** What follows a task type (task_types.py). */
export type TTeamosTaskTypeTransition = {
  id: string;
  to_type_id: string;
  to_type: string;
  trigger: "completed" | "cancelled";
  when_option_id: string | null;
  /** "Field: answer", when only that answer leads on. */
  when: string | null;
};

/** A schedule that makes tasks of a type. */
export type TTeamosTaskSchedule = {
  id: string;
  department_id: string | null;
  department: string | null;
  title: string | null;
  frequency: "daily" | "weekly" | "monthly" | "yearly";
  interval: number;
  /** Weekly: 0 (Monday) to 6 (Sunday). */
  weekdays: number[] | null;
  /** Monthly: 1 to 31, or -1 for the last day. */
  month_day: number | null;
  starts_on: string;
  ends_on: string | null;
  paused: boolean;
};

/** A task type (task_types.py as_dict). */
export type TTeamosTaskType = {
  id: string;
  name: string;
  description: string | null;
  default_department_id: string | null;
  default_department: string | null;
  default_priority: string;
  turnaround_days: number | null;
  fields: TTeamosTemplateField[];
  transitions: TTeamosTaskTypeTransition[];
  schedules: TTeamosTaskSchedule[];
  task_count: number;
  updated_at: string;
};

/** GET …/task-types/: the types, and what they may choose from. */
export type TTeamosTaskTypes = {
  can_edit: boolean;
  types: TTeamosTaskType[];
  options: {
    departments: { id: string; name: string }[];
    fields: TTeamosWorkspaceField[];
    priorities: string[];
    field_types: Record<TTeamosTemplateField["type"], string>;
    triggers: string[];
    frequencies: string[];
  };
};

/** What the task type editor sends. A number field sends what was typed when it is not a number, so the server
 * says what is wrong with it. */
export type TTeamosTaskTypeInput = {
  name: string;
  description: string | null;
  default_department_id: string | null;
  default_priority: string;
  turnaround_days: number | string | null;
  fields: TTeamosTemplateFieldInput[];
  transitions: { to_type_id: string; trigger: string; when_option_id: string | null }[];
  schedules: {
    id?: string;
    frequency: string;
    interval: number | string;
    weekdays: number[] | null;
    month_day: number | string | null;
    title: string | null;
    department_id: string | null;
    starts_on: string | null;
    ends_on: string | null;
    paused: boolean;
  }[];
};

/** An intake template (intake_templates.py as_dict). */
export type TTeamosIntakeTemplate = {
  id: string;
  name: string;
  description: string | null;
  title_pattern: string;
  fields: TTeamosTemplateField[];
  first_types: { id: string; name: string }[];
  updated_at: string;
};

/** GET …/intake-templates/. */
export type TTeamosIntakeTemplates = {
  can_edit: boolean;
  templates: TTeamosIntakeTemplate[];
  options: {
    fields: TTeamosWorkspaceField[];
    field_types: Record<TTeamosTemplateField["type"], string>;
    task_types: { id: string; name: string; has_department: boolean }[];
  };
};

export type TTeamosIntakeTemplateInput = {
  name: string;
  description: string | null;
  title_pattern: string;
  fields: TTeamosTemplateFieldInput[];
  first_type_ids: string[];
};

/** DELETE of a task type or an intake template: what to tell the person. */
export type TTeamosRetired = { retired: boolean; message: string };

/** A setting of the workspace (workspace_settings.py). */
export type TTeamosWorkspaceSetting = {
  key: string;
  value: string | number;
  default: string | number;
  kind: "int" | "text";
  label: string;
  help: string;
  min: number;
  max: number;
  /** Whether the reader may change it: one that only an admin changes is not, for anyone else. */
  editable: boolean;
  /** Set when only an admin of the workspace changes it: why. */
  admin_only: string | null;
};

/** GET …/settings/. */
export type TTeamosWorkspaceSettings = {
  settings: TTeamosWorkspaceSetting[];
  can_edit: boolean;
  terms: TTeamosTerms;
};

/** PATCH …/settings/: the settings, and the keys it saved. */
export type TTeamosWorkspaceSettingsSaved = TTeamosWorkspaceSettings & { changed: string[] };

/** Who sees a dashboard: only its owner, or every member of the workspace (dashboards.py). */
export type TTeamosSharing = "private" | "workspace";

/** The filters every widget that counts work items takes (widgets.py, clean_filters). Which projects it counts
 * is its dashboard's (TTeamosDashboard.project). */
export type TTeamosWidgetFilters = {
  state_groups: string[];
  priorities: string[];
  period: string;
  assignee: "anyone" | "me" | "nobody";
  overdue: boolean;
};

/** A widget's settings: the filters, and the options of its kind (widgets.Option), by their key. */
export type TTeamosWidgetConfig = TTeamosWidgetFilters & Record<string, unknown>;

/** A widget of a dashboard, its settings and its place. */
export type TTeamosWidget = {
  id: string;
  kind: string;
  kind_label: string;
  title: string;
  config: TTeamosWidgetConfig;
  position: number;
  width: number;
  height: number;
  updated_at: string;
};

/** A dashboard as the list gives it; GET of one adds its widgets. */
export type TTeamosDashboard = {
  id: string;
  name: string;
  description: string;
  sharing: TTeamosSharing;
  /** The one project its widgets count, picked when it is made; null: all the projects of whoever is looking. */
  project: { id: string; name: string; identifier: string } | null;
  owner: { id: string; name: string } | null;
  mine: boolean;
  can_edit: boolean;
  widget_count: number;
  created_at: string;
  updated_at: string;
  widgets?: TTeamosWidget[];
};

/** A value an option of a widget kind takes. */
export type TTeamosOptionValue = string | number | boolean;

/** An option of a widget kind, offered as its choices (a yes or no when they are true and false). */
export type TTeamosWidgetOption = {
  key: string;
  label: string;
  hint: string;
  default: TTeamosOptionValue;
  choices: { id: TTeamosOptionValue; label: string }[];
};

/** A kind of widget (widgets.KINDS): its name, what it shows, the size it starts at, whether it takes the work
 * item filters, and its own options. */
export type TTeamosWidgetKind = {
  kind: string;
  label: string;
  description: string;
  width: number;
  height: number;
  filters: boolean;
  options: TTeamosWidgetOption[];
  /** What it shows that its readers may name (a table's columns, a chart's lines), each shown only while the
   * option `when` names has that value. */
  figures: TTeamosWidgetFigure[];
};

/** A figure a widget shows and its usual label (widgets.Figure); config.labels renames it. */
export type TTeamosWidgetFigure = { id: string; label: string; when: { key: string; value: unknown } | null };

/** What a figure is (widgets.MEASURES): how many work items, how many completed, or their time in progress, in
 * whole minutes. */
export type TTeamosMeasure = "items" | "completed" | "average_time" | "total_time";

/** A dashboard template (dashboard_templates.py) a new dashboard may start from. */
export type TTeamosDashboardTemplate = { id: string; name: string; description: string; widget_count: number };

/** What the dashboard and widget editors offer. */
export type TTeamosDashboardChoices = {
  kinds: TTeamosWidgetKind[];
  widths: number[];
  heights: number[];
  sharing: { id: TTeamosSharing; label: string }[];
  projects: { id: string; name: string; identifier: string }[];
  periods: { id: string; label: string }[];
  assignees: { id: string; label: string }[];
  state_groups: string[];
  priorities: string[];
};

/** GET …/dashboards/. */
export type TTeamosDashboards = TTeamosDashboardChoices & {
  dashboards: TTeamosDashboard[];
  templates: TTeamosDashboardTemplate[];
};

/** GET …/dashboards/<id>/. */
export type TTeamosDashboardDetail = TTeamosDashboardChoices & { dashboard: TTeamosDashboard };

/** POST or PATCH of a dashboard. */
export type TTeamosDashboardInput = {
  name?: string;
  description?: string | null;
  sharing?: TTeamosSharing;
  /** A project the person is a member of; null: all the projects of whoever is looking. */
  project?: string | null;
  layout?: { id: string; width: number; height: number }[];
  /** On POST only: start from this template, or as a copy of this dashboard. */
  template?: string;
  copy_of?: string;
};

/** POST or PATCH of a widget. */
export type TTeamosWidgetInput = {
  kind?: string;
  title?: string;
  config?: TTeamosWidgetConfig;
  width?: number;
  height?: number;
};

/** A count by state group, every group named. */
export type TTeamosGroupCounts = Record<"backlog" | "unstarted" | "started" | "completed" | "cancelled", number>;

/** A row of a Table widget: a project or an assignee (id null: the unassigned work items). */
export type TTeamosTableColumn =
  | "total"
  | "pending"
  | "started"
  | "completed"
  | "cancelled"
  | "overdue"
  | "average_time"
  | "total_time";
/** A row of a Table widget: the figures of its columns (by state, or the measures; a time in minutes, null with
 * nothing to average). */
export type TTeamosTableRow = {
  id: string | null;
  label: string;
  identifier?: string;
} & Partial<Record<TTeamosTableColumn, number | null>>;

/** A work item a Work item list widget shows. */
export type TTeamosListedItem = {
  id: string;
  key: string;
  name: string;
  project: { id: string; identifier: string };
  state: { name: string; group: string } | null;
  priority: string;
  assignees: string[];
  target_date: string | null;
  overdue: boolean;
};

/** GET …/widgets/<id>/data/: a widget's figures, counted for the person looking, by its kind. */
export type TTeamosWidgetData = {
  widget: string;
  hidden_projects: number;
  note: string | null;
} & (
  | { kind: "count"; measure: TTeamosMeasure; value: number | null; before: number | null; compared: boolean }
  | {
      kind: "bar";
      by: "state_group" | "priority" | "assignee" | "project";
      stack: boolean;
      groups: { id: keyof TTeamosGroupCounts; label: string }[];
      bars: { id: string | null; label: string; total: number; counts?: TTeamosGroupCounts }[];
      more: number;
      total: number;
      notes: string[];
    }
  | {
      kind: "line";
      unit: "day" | "week" | "month";
      /** Its values are times in minutes, not counts. */
      minutes: boolean;
      points: string[];
      series: { id: string; label: string; values: number[] }[];
      more: number;
    }
  | {
      kind: "table";
      rows_by: "project" | "assignee";
      columns: { id: TTeamosTableColumn; label: string }[];
      rows: TTeamosTableRow[];
      totals: Partial<Record<TTeamosTableColumn, number | null>> | null;
      more: number;
      notes: string[];
    }
  | { kind: "list"; items: TTeamosListedItem[]; total: number }
  | {
      kind: "leaderboard";
      order: "most" | "least";
      measure: TTeamosMeasure;
      people: { id: string; name: string; value: number }[];
      population: number;
    }
);

/** Survey jobs: whether the module is on, and in which project (apps/api/plane/teamos/surveys.py). */
export type TTeamosSurveysSetup = {
  project: {
    id: string;
    name: string;
    identifier: string;
    missing: string[];
    /** The state a released job goes back to: the project's Unstarted state. */
    ready: string | null;
    /** Where a new work item of the project starts; ready for survey only when it is that state. */
    starts_in: { name: string; ready: boolean } | null;
  } | null;
  can_set_up: boolean;
  /** The workspace's projects, for an admin of the workspace. */
  projects?: { id: string; name: string; identifier: string }[];
  done?: string;
};

export type TTeamosSurveyPerson = { id: string; name: string };

export type TTeamosSurveyVisit = {
  number: number;
  surveyor: TTeamosSurveyPerson | null;
  started_at: string;
  ended_at: string | null;
  ended_how: "submitted" | "released" | null;
  minutes: number | null;
  was_assigned: boolean;
};

/** A survey job: the work item, its surveyor and its visits; "you" says what the person may do. */
export type TTeamosSurveyJob = {
  id: string;
  key: string;
  name: string;
  url: string;
  project: { id: string; name: string; identifier: string };
  state: { id: string; name: string; group: string } | null;
  surveyor: TTeamosSurveyPerson | null;
  assignees: TTeamosSurveyPerson[];
  start_date: string | null;
  target_date: string | null;
  completed_at: string | null;
  open_visit: number | null;
  visits: TTeamosSurveyVisit[];
  minutes_on_survey: number;
  you: { member: boolean; admin: boolean; clocked_in: boolean };
};

export type TTeamosSurveyAnswer = { message: string; job: TTeamosSurveyJob };
