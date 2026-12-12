/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosWorkItemField } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** A work item's template fields (apps/api/plane/teamos/work_items.py). */
export class TeamosWorkItemsService extends TeamosAPIService {
  private url(workspaceSlug: string, projectId: string, issueId: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/projects/${projectId}/work-items/${issueId}/fields/`;
  }

  async fields(workspaceSlug: string, projectId: string, issueId: string): Promise<TTeamosWorkItemField[]> {
    const answer = await this.read<{ fields: TTeamosWorkItemField[] }>(this.url(workspaceSlug, projectId, issueId));
    return answer.fields;
  }

  async change(
    workspaceSlug: string,
    projectId: string,
    issueId: string,
    values: Record<string, string | boolean | null>
  ): Promise<TTeamosWorkItemField[]> {
    const answer = await this.send<{ fields: TTeamosWorkItemField[] }>(
      "patch",
      this.url(workspaceSlug, projectId, issueId),
      { values }
    );
    return answer.fields;
  }
}
