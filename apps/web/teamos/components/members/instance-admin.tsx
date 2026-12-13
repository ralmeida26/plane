/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * The instance admin's place in Plane's Members settings (apps/web/components/workspace/settings/member-columns.tsx,
 * marked lines): their row says "Instance admin", has no role select and no menu (Remove, Leave), since the server
 * refuses all three (apps/api/plane/teamos/members.py). In a project's Members settings
 * (apps/web/components/project/settings/member-columns.tsx, marked lines) their row has the same badge and no menu;
 * their project role stays Plane's. When the list cannot be read, the page stays as Plane has it, and the server
 * still refuses with the reason.
 *
 * The super user. The instance admin is the company's super user: only they invite, promote, demote, deactivate or
 * reactivate an admin, and only they change anyone's role. For any other admin, every row has a fixed role, and an
 * admin's row has no Deactivate or Reactivate (useTeamosAdminRules). A deactivated member's row has Reactivate
 * (useTeamosReactivate), which brings them back with the role they had.
 */

import useSWR from "swr";
import { EUserPermissions } from "@plane/constants";
import { Badge } from "@makeplane/propel/components/badge";
import { setToast } from "@plane/blocks/toast";
import { useMember } from "@/hooks/store/use-member";
import { toTeamosError } from "@/teamos/services/api.service";
import { TeamosMembersService } from "@/teamos/services/members.service";

const service = new TeamosMembersService();

export const TEAMOS_INSTANCE_ADMIN_LOCKED =
  "The instance admin's role in the workspace cannot be changed, and they cannot be removed from it or leave it.";

export const TEAMOS_INSTANCE_ADMIN_PROJECT_LOCKED = "The instance admin cannot be removed from a project, or leave it.";

export const TEAMOS_ADMIN_SUPER_USER_ONLY =
  "Only the super user (the instance admin) can change or deactivate an admin.";

function useInstanceAdminsAnswer(workspaceSlug: string) {
  const { data } = useSWR(
    workspaceSlug ? `TEAMOS_INSTANCE_ADMINS_${workspaceSlug}` : null,
    () => service.instanceAdmins(workspaceSlug),
    { revalidateOnFocus: false }
  );
  return data;
}

/** The user ids of the workspace's instance admins, read once for the whole page. */
export function useTeamosInstanceAdmins(workspaceSlug: string): ReadonlySet<string> {
  return new Set(useInstanceAdminsAnswer(workspaceSlug)?.user_ids ?? []);
}

/**
 * What the signed-in admin may do with a member of this role: change it or deactivate them (`canManage`), and
 * whether Admin is offered in the role select (`canMakeAdmin`). Only the super user manages admins. While the
 * answer is not read yet, the page stays as Plane has it; the server refuses with the reason all the same.
 */
export function useTeamosAdminRules(workspaceSlug: string, role: EUserPermissions) {
  const answer = useInstanceAdminsAnswer(workspaceSlug);
  const isSuperUser = answer === undefined || answer.is_super_user !== false;
  // Only the super user changes anyone's role (AXX-92); admins still deactivate and reactivate members.
  return {
    canManage: isSuperUser || role !== EUserPermissions.ADMIN,
    canMakeAdmin: isSuperUser,
    canChangeRole: isSuperUser,
  };
}

/** Reactivate a deactivated member, with a toast, then read Plane's members again. */
export function useTeamosReactivate() {
  const {
    workspace: { fetchWorkspaceMembers },
  } = useMember();
  return async (workspaceSlug: string, userId: string, name: string) => {
    try {
      await service.reactivate(workspaceSlug, userId);
      setToast({
        type: "success",
        title: "Member reactivated",
        message: `${name} can sign in to the workspace again.`,
      });
    } catch (error) {
      setToast({ type: "error", title: "Not reactivated", message: toTeamosError(error).message });
    }
    await fetchWorkspaceMembers(workspaceSlug).catch(() => undefined);
  };
}

/** Whether this member's place is locked: they are an instance admin. */
export function useTeamosLockedMember(workspaceSlug: string, userId: string): boolean {
  return useTeamosInstanceAdmins(workspaceSlug).has(userId);
}

/** "Instance admin", after the name of a member who is one, with why their row cannot be changed. */
export function TeamosInstanceAdminBadge({
  workspaceSlug,
  userId,
  reason = TEAMOS_INSTANCE_ADMIN_LOCKED,
}: {
  workspaceSlug: string;
  userId: string;
  reason?: string;
}) {
  if (!useTeamosLockedMember(workspaceSlug, userId)) return null;
  return (
    <span className="flex shrink-0" title={reason}>
      <Badge variant="neutral" size="sm" label="Instance admin" />
    </span>
  );
}
