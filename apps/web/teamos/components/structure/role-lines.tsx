/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { sortBy } from "lodash-es";
import Link from "next/link";
import { Badge } from "@makeplane/propel/components/badge";
import { cn } from "@plane/utils";
import { TreeBranch, TreeItem, TreeRoot } from "@/teamos/components/chart/tree";
import type { TTeamosRole, TTeamosStructure } from "@/teamos/types";

/**
 * Structure › Roles as reporting lines: each role under the role it reports to, top first, with who holds
 * it. The role map, as test-plane's Roles part drew it (static/org.html, rolesForest).
 */
export function RoleLines({ workspaceSlug, structure }: { workspaceSlug: string; structure: TTeamosStructure }) {
  const { roles, departments, levels } = structure;
  const ids = new Set(roles.map((role) => role.id));
  const rank = new Map(levels.map((level) => [level.id, level.rank]));
  const order = (list: TTeamosRole[]) =>
    sortBy(list, [(role) => rank.get(role.level_id) ?? Number.POSITIVE_INFINITY, (role) => role.name.toLowerCase()]);
  const below = new Map<string, TTeamosRole[]>();
  for (const role of roles) {
    if (role.reports_to_role_id && ids.has(role.reports_to_role_id)) {
      below.set(role.reports_to_role_id, [...(below.get(role.reports_to_role_id) ?? []), role]);
    }
  }
  const tops = roles.filter((role) => !role.reports_to_role_id || !ids.has(role.reports_to_role_id));
  const seen = new Set<string>();

  const node = (role: TTeamosRole) => {
    seen.add(role.id);
    const under = order(below.get(role.id) ?? []).filter((r) => !seen.has(r.id));
    return (
      <TreeItem
        key={role.id}
        node={
          <RoleBox
            workspaceSlug={workspaceSlug}
            role={role}
            department={departments.find((d) => d.id === role.department_id)?.name ?? ""}
            level={levels.find((level) => level.id === role.level_id)?.name ?? ""}
          />
        }
      >
        {under.length > 0 && <TreeBranch>{under.map(node)}</TreeBranch>}
      </TreeItem>
    );
  };

  if (!roles.length) return <p className="text-body-sm-regular text-tertiary">No roles yet.</p>;
  return (
    <div className="flex flex-col gap-3">
      <div className="overflow-x-auto">
        <TreeRoot label="Reporting lines">{order(tops).map(node)}</TreeRoot>
      </div>
      <p className="text-body-xs-regular text-tertiary">
        Each box is a role, under the role it reports to. A dashed box is a vacant role.
      </p>
    </div>
  );
}

function RoleBox({
  workspaceSlug,
  role,
  department,
  level,
}: {
  workspaceSlug: string;
  role: TTeamosRole;
  department: string;
  level: string;
}) {
  const vacant = role.holders.length === 0;
  const person = (p: { id: string; full_name: string }) => (
    <Link key={p.id} href={`/${workspaceSlug}/teamos/people/${p.id}/`} className="hover:underline">
      {p.full_name}
    </Link>
  );
  return (
    <div
      className={cn(
        "flex w-72 flex-col gap-0.5 rounded-md border px-3 py-2",
        vacant ? "border-dashed border-strong" : "border-subtle bg-layer-1"
      )}
    >
      <span className="flex items-center gap-2 text-body-sm-medium text-primary">
        {role.name}
        {role.is_lead && <Badge variant="brand" size="sm" label="Lead role" />}
      </span>
      <span className="text-body-xs-regular text-secondary">{[department, level].filter(Boolean).join(" · ")}</span>
      <span className="text-body-xs-regular text-tertiary">
        {vacant ? "Vacant" : <>Held by {role.holders.map((p, i) => [i ? ", " : null, person(p)])}</>}
        {role.acting_person && <> · acting: {person(role.acting_person)}</>}
      </span>
    </div>
  );
}
