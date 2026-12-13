/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { observer } from "mobx-react";
import { useParams } from "react-router";
import { WebhooksOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";
import { PageHead } from "@/components/core/page-title";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { SettingsPageHeader } from "@/components/settings/page-header";
import { useProject } from "@/hooks/store/use-project";
import { TeamosHookPage } from "@/teamos/components/hooks/hook";

/**
 * /:workspaceSlug/settings/projects/:projectId/hooks/:hookId: one hook, with its delivery log, inside Plane's
 * project settings. Only an admin of the project, or of the workspace, opens it.
 */
function HookSettingsPage() {
  const { workspaceSlug, projectId, hookId } = useParams();
  const { currentProjectDetails } = useProject();
  const header = (
    <SettingsPageHeader
      leftItem={
        <Breadcrumbs>
          <Breadcrumbs.Item
            component={
              <BreadcrumbLink
                label="Hooks"
                href={`/${workspaceSlug}/settings/projects/${projectId}/hooks/`}
                icon={<WebhooksOutline className="size-4 text-tertiary" />}
              />
            }
          />
        </Breadcrumbs>
      }
    />
  );
  return (
    <SettingsContentWrapper header={header}>
      <PageHead title={currentProjectDetails?.name ? `${currentProjectDetails.name} - Hook` : undefined} />
      <TeamosHookPage workspaceSlug={workspaceSlug ?? ""} projectId={projectId ?? ""} hookId={hookId ?? ""} />
    </SettingsContentWrapper>
  );
}

export default observer(HookSettingsPage);
