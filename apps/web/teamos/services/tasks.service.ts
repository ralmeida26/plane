/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosRulesRun } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

export type TTeamosTasksProject = {
  project: { id: string; name: string; identifier: string; missing: string[] } | null;
  can_set_up: boolean;
  projects?: { id: string; name: string; identifier: string }[];
};

/** The company's Tasks project (tasks_project.py), and the task rules, now (task_rules.py). */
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

  /** The task rules' jobs, now (task_rules.py). */
  async runRules(workspaceSlug: string): Promise<TTeamosRulesRun> {
    return this.send<TTeamosRulesRun>("post", `${this.base(workspaceSlug)}rules/run/`, {});
  }
}
