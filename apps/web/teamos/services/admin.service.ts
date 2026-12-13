/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type {
  TTeamosAdminSetup,
  TTeamosAuditPage,
  TTeamosIntakeTemplateInput,
  TTeamosIntakeTemplates,
  TTeamosRetired,
  TTeamosWorkspaceSettings,
  TTeamosWorkspaceSettingsSaved,
  TTeamosTaskTypeInput,
  TTeamosTaskTypes,
} from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** What the audit log's filters ask for. */
export type TTeamosAuditQuery = { area?: string; q?: string; from?: string; to?: string; before?: string | null };

/**
 * The Admin page: its set-up check (admin.py), the task types (task_types.py), the intake templates
 * (intake_templates.py), the workspace's settings (workspace_settings.py) and the audit trail (audit.py).
 */
export class TeamosAdminService extends TeamosAPIService {
  private base(workspaceSlug: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/`;
  }

  async setup(workspaceSlug: string): Promise<TTeamosAdminSetup> {
    return this.read<TTeamosAdminSetup>(`${this.base(workspaceSlug)}admin/setup/`);
  }

  async taskTypes(workspaceSlug: string): Promise<TTeamosTaskTypes> {
    return this.read<TTeamosTaskTypes>(`${this.base(workspaceSlug)}task-types/`);
  }

  async addTaskType(workspaceSlug: string, input: TTeamosTaskTypeInput): Promise<unknown> {
    return this.send("post", `${this.base(workspaceSlug)}task-types/`, input);
  }

  async changeTaskType(workspaceSlug: string, typeId: string, input: TTeamosTaskTypeInput): Promise<unknown> {
    return this.send("patch", `${this.base(workspaceSlug)}task-types/${typeId}/`, input);
  }

  async retireTaskType(workspaceSlug: string, typeId: string): Promise<TTeamosRetired> {
    return this.send<TTeamosRetired>("delete", `${this.base(workspaceSlug)}task-types/${typeId}/`);
  }

  async intakeTemplates(workspaceSlug: string): Promise<TTeamosIntakeTemplates> {
    return this.read<TTeamosIntakeTemplates>(`${this.base(workspaceSlug)}intake-templates/`);
  }

  async addIntakeTemplate(workspaceSlug: string, input: TTeamosIntakeTemplateInput): Promise<unknown> {
    return this.send("post", `${this.base(workspaceSlug)}intake-templates/`, input);
  }

  async changeIntakeTemplate(
    workspaceSlug: string,
    templateId: string,
    input: TTeamosIntakeTemplateInput
  ): Promise<unknown> {
    return this.send("patch", `${this.base(workspaceSlug)}intake-templates/${templateId}/`, input);
  }

  async retireIntakeTemplate(workspaceSlug: string, templateId: string): Promise<TTeamosRetired> {
    return this.send<TTeamosRetired>("delete", `${this.base(workspaceSlug)}intake-templates/${templateId}/`);
  }

  async settings(workspaceSlug: string): Promise<TTeamosWorkspaceSettings> {
    return this.read<TTeamosWorkspaceSettings>(`${this.base(workspaceSlug)}settings/`);
  }

  async saveSettings(
    workspaceSlug: string,
    values: Record<string, string | number>
  ): Promise<TTeamosWorkspaceSettingsSaved> {
    return this.send<TTeamosWorkspaceSettingsSaved>("patch", `${this.base(workspaceSlug)}settings/`, values);
  }

  /** One page of the trail, newest first, with the filters. */
  async trail(workspaceSlug: string, query: TTeamosAuditQuery): Promise<TTeamosAuditPage> {
    const params = Object.fromEntries(Object.entries(query).filter(([, value]) => value));
    return this.read<TTeamosAuditPage>(`${this.base(workspaceSlug)}audit/`, params);
  }
}

export const adminService = new TeamosAdminService();
