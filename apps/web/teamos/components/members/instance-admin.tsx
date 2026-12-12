/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * The instance admin's place in Plane's Members settings (apps/web/components/workspace/settings/member-columns.tsx,
 * marked lines): their row says "Instance admin", has no role select and no menu (Remove, Leave), since the server
 * refuses all three (apps/api/plane/teamos/members.py). When the list cannot be read, the page stays as Plane has
 * it, and the server still refuses with the reason.
 */

import useSWR from "swr";
import { Badge } from "@makeplane/propel/components/badge";
import { TeamosMembersService } from "@/teamos/services/members.service";

const service = new TeamosMembersService();

export const TEAMOS_INSTANCE_ADMIN_LOCKED =
  "The instance admin's role in the workspace cannot be changed, and they cannot be removed from it or leave it.";

/** The user ids of the workspace's instance admins, read once for the whole page. */
export function useTeamosInstanceAdmins(workspaceSlug: string): ReadonlySet<string> {
  const { data } = useSWR(
    workspaceSlug ? `TEAMOS_INSTANCE_ADMINS_${workspaceSlug}` : null,
    () => service.instanceAdmins(workspaceSlug),
    { revalidateOnFocus: false }
  );
  return new Set(data?.user_ids ?? []);
}

/** Whether this member's place is locked: they are an instance admin. */
export function useTeamosLockedMember(workspaceSlug: string, userId: string): boolean {
  return useTeamosInstanceAdmins(workspaceSlug).has(userId);
}

/** "Instance admin", after the name of a member who is one, with why their row cannot be changed. */
export function TeamosInstanceAdminBadge({ workspaceSlug, userId }: { workspaceSlug: string; userId: string }) {
  if (!useTeamosLockedMember(workspaceSlug, userId)) return null;
  return (
    <span className="flex shrink-0" title={TEAMOS_INSTANCE_ADMIN_LOCKED}>
      <Badge variant="neutral" size="sm" label="Instance admin" />
    </span>
  );
}
