/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { observer } from "mobx-react";
import useSWR from "swr";
import { CloseOutline, TickOutline } from "@makeplane/propel/icons";
import { useTeamosAccess } from "@/teamos/hooks/use-teamos";
import type {
  TTeamosAccess,
  TTeamosPermission,
  TTeamosPermissionSource,
  TTeamosPlaneRole,
  TTeamosVisibilityScope,
} from "@/teamos/types";

const PLANE_ROLE: Record<TTeamosPlaneRole, string> = { admin: "Admin", member: "Member", guest: "Guest" };

const PERMISSIONS: [TTeamosPermission, string][] = [
  ["can_create_tickets", "Create tickets"],
  ["can_create_projects", "Create projects"],
  ["can_assign", "Assign work"],
  ["can_reassign", "Reassign work"],
  ["can_edit_chart", "Manage the company set-up"],
];

const SOURCE: Record<TTeamosPermissionSource, string> = {
  role: "from your role",
  level: "from your level",
  auto: "from your place in the chart",
  admin: "as a workspace admin",
  not_in_chart: "as someone not in the org chart",
};

const SEES: Record<TTeamosVisibilityScope, string> = {
  self: "Only your own work",
  own: "Your department",
  below: "Your department and the departments below it",
  all: "Every department",
};

/** From the departments our API worked out (null: any department), not the role's own list. */
function assignsTo(access: TTeamosAccess): string {
  const departments = access.assignable_departments;
  if (departments === null) return "Anyone, in any department";
  if (departments.length === 0) return "Nobody";
  if (departments.length === 1) return "The people of your department";
  return `The people of ${departments.length} departments, yours among them`;
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-4 py-2">
      <dt className="w-40 flex-shrink-0 text-body-sm-regular text-tertiary">{label}</dt>
      <dd className="text-body-sm-regular text-primary">{children}</dd>
    </div>
  );
}

/** What the signed-in person may do in this workspace, as our API says (GET …/me/). */
export const MyAccess = observer(function MyAccess({ workspaceSlug }: { workspaceSlug: string }) {
  const { getAccess, getError, fetchAccess } = useTeamosAccess();
  useSWR(`TEAMOS_ACCESS_${workspaceSlug}`, () => fetchAccess(workspaceSlug), {
    revalidateIfStale: false,
    revalidateOnFocus: false,
  });
  const access = getAccess(workspaceSlug);
  const error = getError(workspaceSlug);

  if (!access && error)
    return (
      <p role="alert" className="text-body-sm-regular text-danger-primary">
        Your access could not be read: {error.message}
      </p>
    );
  if (!access) return <p className="text-body-sm-regular text-tertiary">Reading your access…</p>;

  const { person, permissions, sources } = access;
  return (
    <dl className="flex flex-col divide-y divide-subtle">
      <Row label="Plane role">{PLANE_ROLE[access.plane_role] ?? access.plane_role}</Row>
      <Row label="In the org chart">
        {person
          ? [person.full_name, person.role.name, person.department?.name].filter(Boolean).join(", ")
          : "Not in this workspace's org chart"}
      </Row>
      <Row label="You may">
        <ul className="flex flex-col gap-1.5">
          {PERMISSIONS.map(([key, label]) => (
            <li key={key} className="flex items-center gap-2">
              {permissions[key] ? (
                <TickOutline className="size-4 text-success-primary" aria-label="Yes" />
              ) : (
                <CloseOutline className="size-4 text-tertiary" aria-label="No" />
              )}
              <span className={permissions[key] ? "" : "text-tertiary"}>{label}</span>
              <span className="text-tertiary">({SOURCE[sources[key]] ?? sources[key]})</span>
            </li>
          ))}
        </ul>
      </Row>
      <Row label="You see the work of">{SEES[permissions.visibility_scope] ?? permissions.visibility_scope}</Row>
      <Row label="You may assign work to">{assignsTo(access)}</Row>
    </dl>
  );
});
