/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * The Designation column of Plane's Members settings (apps/web/components/workspace/settings/useMemberColumns.tsx,
 * marked lines): each member's role in the org chart, their job title. The instance admin and the workspace's
 * admins give a member a role, or change it, from a select here (apps/api/plane/teamos/designations.py); everyone
 * else reads it. A deactivated role is not offered to anyone who does not hold it already. When the answer cannot
 * be read, the column is empty.
 */

import useSWR from "swr";
import { Select } from "@plane/blocks/select";
import { setToast } from "@plane/blocks/toast";
import { toTeamosError } from "@/teamos/services/api.service";
import { TeamosMembersService } from "@/teamos/services/members.service";
import type { TTeamosDesignations } from "@/teamos/types";

const service = new TeamosMembersService();

type TOption = TTeamosDesignations["roles"][number];

const key = (workspaceSlug: string) => `TEAMOS_DESIGNATIONS_${workspaceSlug}`;

export function useTeamosDesignations(workspaceSlug: string) {
  return useSWR(workspaceSlug ? key(workspaceSlug) : null, () => service.designations(workspaceSlug), {
    revalidateOnFocus: false,
  });
}

export function TeamosDesignationColumn({
  workspaceSlug,
  userId,
  isSuspended,
}: {
  workspaceSlug: string;
  userId: string;
  isSuspended: boolean;
}) {
  const { data, mutate } = useTeamosDesignations(workspaceSlug);
  if (!data || isSuspended) return null;
  const held = data.members[userId];
  const label = held ? held.role_name : "None";
  if (!data.can_assign) {
    return <div className="w-40 truncate text-secondary">{label}</div>;
  }
  const options = data.roles.filter((r) => r.is_active || r.id === held?.role_id);
  const choose = (roleId: string) => {
    const role = data.roles.find((r) => r.id === roleId);
    if (!role || role.id === held?.role_id) return;
    void (async () => {
      try {
        await mutate(await service.assignDesignation(workspaceSlug, userId, role.id), { revalidate: false });
        setToast({ type: "success", title: "Designation saved", message: `Now ${role.name}.` });
      } catch (error) {
        setToast({ type: "error", title: "Designation not saved", message: toTeamosError(error).message });
      }
    })();
  };
  return (
    <div className="w-40">
      <Select<TOption>
        value={data.roles.find((r) => r.id === held?.role_id) ?? null}
        onChange={choose}
        getValues={() => options}
        getOptionValue={(role) => role.id}
        getOptionLabel={(role) => `${role.name} · ${role.department_name}`}
        showSearch
        pinSelected={false}
      >
        <Select.Trigger<TOption> variant="select-ghost-md">
          <span className="min-w-0 flex-1 truncate text-left">{label}</span>
        </Select.Trigger>
      </Select>
    </div>
  );
}
