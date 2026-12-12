/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosTemplate, TTeamosTemplateInput, TTeamosTemplates } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** A project's work item templates (apps/api/plane/teamos/work_item_templates.py). */
export class TeamosTemplatesService extends TeamosAPIService {
  private base(workspaceSlug: string, projectId: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/projects/${projectId}/templates/`;
  }

  async list(workspaceSlug: string, projectId: string): Promise<TTeamosTemplates> {
    return this.read<TTeamosTemplates>(this.base(workspaceSlug, projectId));
  }

  async add(workspaceSlug: string, projectId: string, template: TTeamosTemplateInput): Promise<TTeamosTemplate> {
    return this.send<TTeamosTemplate>("post", this.base(workspaceSlug, projectId), template);
  }

  async change(
    workspaceSlug: string,
    projectId: string,
    templateId: string,
    template: Partial<TTeamosTemplateInput>
  ): Promise<TTeamosTemplate> {
    return this.send<TTeamosTemplate>("patch", `${this.base(workspaceSlug, projectId)}${templateId}/`, template);
  }

  async remove(
    workspaceSlug: string,
    projectId: string,
    templateId: string
  ): Promise<{ removed: boolean; message: string }> {
    return this.send<{ removed: boolean; message: string }>(
      "delete",
      `${this.base(workspaceSlug, projectId)}${templateId}/`
    );
  }
}
