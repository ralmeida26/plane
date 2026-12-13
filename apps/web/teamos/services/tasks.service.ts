/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type {
  TTeamosBulkReassign,
  TTeamosRulesRun,
  TTeamosSavedFilter,
  TTeamosTaskChange,
  TTeamosTaskDetail,
  TTeamosTaskInput,
  TTeamosTaskList,
  TTeamosTaskRow,
  TTeamosTasksMeta,
} from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

export type TTeamosTasksProject = {
  project: { id: string; name: string; identifier: string; missing: string[] } | null;
  can_set_up: boolean;
  projects?: { id: string; name: string; identifier: string }[];
};

/**
 * The company's tasks: the Tasks project (tasks_project.py), making tasks and intakes (work_tasks.py), what
 * the Tasks page reads and changes (task_board.py), saved filters and bulk reassign (tickets.py).
 */
export class TeamosTasksService extends TeamosAPIService {
  private base(workspaceSlug: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/`;
  }

  async project(workspaceSlug: string): Promise<TTeamosTasksProject> {
    return this.read<TTeamosTasksProject>(`${this.base(workspaceSlug)}tasks/project/`);
  }

  async pickProject(workspaceSlug: string, projectId: string): Promise<TTeamosTasksProject & { done: string }> {
    return this.send("put", `${this.base(workspaceSlug)}tasks/project/`, { project_id: projectId });
  }

  async meta(workspaceSlug: string): Promise<TTeamosTasksMeta> {
    return this.read<TTeamosTasksMeta>(`${this.base(workspaceSlug)}tasks/meta/`);
  }

  async list(workspaceSlug: string, query: Record<string, string>): Promise<TTeamosTaskList> {
    return this.read<TTeamosTaskList>(`${this.base(workspaceSlug)}tasks/`, query);
  }

  async detail(workspaceSlug: string, taskId: string): Promise<TTeamosTaskDetail> {
    return this.read<TTeamosTaskDetail>(`${this.base(workspaceSlug)}tasks/${taskId}/`);
  }

  async create(
    workspaceSlug: string,
    task: TTeamosTaskInput
  ): Promise<{ task: TTeamosTaskRow & { key: string }; routed: string | null }> {
    return this.send("post", `${this.base(workspaceSlug)}tasks/`, task);
  }

  async submitIntake(
    workspaceSlug: string,
    templateId: string,
    values: Record<string, string>
  ): Promise<{ parent: { key: string; name: string }; tasks: { key: string; name: string }[] }> {
    return this.send("post", `${this.base(workspaceSlug)}intake-templates/${templateId}/submit/`, { values });
  }

  async change(workspaceSlug: string, taskId: string, change: TTeamosTaskChange): Promise<TTeamosTaskDetail> {
    return this.send<TTeamosTaskDetail>("patch", `${this.base(workspaceSlug)}tasks/${taskId}/`, change);
  }

  /** take, release or restore: the task as it is afterwards. */
  async act(workspaceSlug: string, taskId: string, action: "take" | "release" | "restore"): Promise<TTeamosTaskDetail> {
    return this.send<TTeamosTaskDetail>("post", `${this.base(workspaceSlug)}tasks/${taskId}/${action}/`);
  }

  async comment(workspaceSlug: string, taskId: string, text: string): Promise<TTeamosTaskDetail> {
    return this.send<TTeamosTaskDetail>("post", `${this.base(workspaceSlug)}tasks/${taskId}/comments/`, { text });
  }

  async filters(workspaceSlug: string): Promise<{ filters: TTeamosSavedFilter[] }> {
    return this.read<{ filters: TTeamosSavedFilter[] }>(`${this.base(workspaceSlug)}filters/`);
  }

  async saveFilter(
    workspaceSlug: string,
    filter: { name: string; filter: Record<string, string>; pinned: boolean }
  ): Promise<{ filter: TTeamosSavedFilter }> {
    return this.send("post", `${this.base(workspaceSlug)}filters/`, filter);
  }

  async deleteFilter(workspaceSlug: string, filterId: string): Promise<{ deleted: boolean }> {
    return this.send("delete", `${this.base(workspaceSlug)}filters/${filterId}/`);
  }

  async bulkReassign(
    workspaceSlug: string,
    body: {
      from_user_id: string;
      to_user_id: string | null;
      handover_note?: string;
      confirm?: boolean;
      dry_run?: boolean;
    }
  ): Promise<TTeamosBulkReassign> {
    return this.send<TTeamosBulkReassign>("post", `${this.base(workspaceSlug)}tasks/bulk-reassign/`, body);
  }

  /** The task rules' jobs, now (task_rules.py). */
  async runRules(workspaceSlug: string): Promise<TTeamosRulesRun> {
    return this.send<TTeamosRulesRun>("post", `${this.base(workspaceSlug)}rules/run/`, {});
  }
}
