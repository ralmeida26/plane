/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { observer } from "mobx-react";
import { useParams } from "react-router";
import { TemplatesOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";
import { PageHead } from "@/components/core/page-title";
import { SettingsContentWrapper } from "@/components/settings/content-wrapper";
import { SettingsPageHeader } from "@/components/settings/page-header";
import { useProject } from "@/hooks/store/use-project";
import { TeamosProjectTemplates } from "@/teamos/components/templates/templates";

/**
 * /:workspaceSlug/settings/projects/:projectId/templates: the project's work item templates, inside Plane's
 * project settings (teamos/routes.ts nests it in Plane's own layouts). Every member of the project reads them;
 * an admin of the project or of the workspace changes them.
 */
function TemplatesSettingsPage() {
  const { workspaceSlug, projectId } = useParams();
  const { currentProjectDetails } = useProject();
  const header = (
    <SettingsPageHeader
      leftItem={
        <Breadcrumbs>
          <Breadcrumbs.Item
            component={
              <BreadcrumbLink label="Templates" icon={<TemplatesOutline className="size-4 text-tertiary" />} />
            }
          />
        </Breadcrumbs>
      }
    />
  );
  return (
    <SettingsContentWrapper header={header}>
      <PageHead title={currentProjectDetails?.name ? `${currentProjectDetails.name} - Templates` : undefined} />
      <TeamosProjectTemplates workspaceSlug={workspaceSlug ?? ""} projectId={projectId ?? ""} />
    </SettingsContentWrapper>
  );
}

export default observer(TemplatesSettingsPage);
