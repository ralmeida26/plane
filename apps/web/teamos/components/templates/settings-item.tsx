/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * "Templates" in Plane's project settings menu, under Work structure after Labels: a marked line in
 * apps/web/components/settings/project/sidebar/item-categories.tsx renders it in every category, and it shows
 * only in that one.
 */

import { usePathname } from "next/navigation";
import { useParams } from "react-router";
import { TemplatesOutline } from "@makeplane/propel/icons";
import { PROJECT_SETTINGS_CATEGORY } from "@plane/constants";
import { SettingsSidebarItem } from "@/components/settings/sidebar/item";

export function TeamosProjectSettingsItems({
  category,
  projectId,
}: {
  category: PROJECT_SETTINGS_CATEGORY;
  projectId: string;
}) {
  const { workspaceSlug } = useParams();
  const pathname = usePathname();
  if (category !== PROJECT_SETTINGS_CATEGORY.WORK_STRUCTURE) return null;
  const href = `/${workspaceSlug}/settings/projects/${projectId}/templates/`;
  return (
    <SettingsSidebarItem
      as="link"
      href={href}
      isActive={pathname.startsWith(href)}
      icon={TemplatesOutline}
      label="Templates"
    />
  );
}
