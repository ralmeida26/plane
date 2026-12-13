/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * "Templates" and "Hooks" in Plane's project settings menu, under Work structure after Labels: a marked line in
 * apps/web/components/settings/project/sidebar/item-categories.tsx renders this in every category, and it shows
 * only in that one. Hooks shows only to an admin of the project (Plane counts an admin of the workspace who is in
 * the project as one), who alone may open it.
 */

import { observer } from "mobx-react";
import { usePathname } from "next/navigation";
import { useParams } from "react-router";
import { TemplatesOutline, WebhooksOutline } from "@makeplane/propel/icons";
import { EUserPermissionsLevel, PROJECT_SETTINGS_CATEGORY } from "@plane/constants";
import { EUserProjectRoles } from "@plane/types";
import { SettingsSidebarItem } from "@/components/settings/sidebar/item";
import { useUserPermissions } from "@/hooks/store/user";

export const TeamosProjectSettingsItems = observer(function TeamosProjectSettingsItems({
  category,
  projectId,
}: {
  category: PROJECT_SETTINGS_CATEGORY;
  projectId: string;
}) {
  const { workspaceSlug } = useParams();
  const pathname = usePathname();
  const { allowPermissions } = useUserPermissions();
  if (category !== PROJECT_SETTINGS_CATEGORY.WORK_STRUCTURE) return null;
  const base = `/${workspaceSlug}/settings/projects/${projectId}`;
  const admin = allowPermissions([EUserProjectRoles.ADMIN], EUserPermissionsLevel.PROJECT, workspaceSlug, projectId);
  return (
    <>
      <SettingsSidebarItem
        as="link"
        href={`${base}/templates/`}
        isActive={pathname.startsWith(`${base}/templates/`)}
        icon={TemplatesOutline}
        label="Templates"
      />
      {admin && (
        <SettingsSidebarItem
          as="link"
          href={`${base}/hooks/`}
          isActive={pathname.startsWith(`${base}/hooks/`)}
          icon={WebhooksOutline}
          label="Hooks"
        />
      )}
    </>
  );
});
