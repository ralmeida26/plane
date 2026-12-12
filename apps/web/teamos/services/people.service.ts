/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosChart, TTeamosPeople, TTeamosPersonReview, TTeamosProfile } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** The people of a workspace's org chart (apps/api/plane/teamos/people.py). */
export class TeamosPeopleService extends TeamosAPIService {
  private url(workspaceSlug: string, personId?: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/people/${personId ? `${personId}/` : ""}`;
  }

  async getPeople(workspaceSlug: string): Promise<TTeamosPeople> {
    return this.read<TTeamosPeople>(this.url(workspaceSlug));
  }

  /** My chart: the chart of today (…/chart/). */
  async getChart(workspaceSlug: string): Promise<TTeamosChart> {
    return this.read<TTeamosChart>(`/api/teamos/workspaces/${workspaceSlug}/chart/`);
  }

  async getProfile(workspaceSlug: string, personId: string): Promise<TTeamosProfile> {
    return this.read<TTeamosProfile>(this.url(workspaceSlug, personId));
  }

  /** The review step of adding someone, or of changing them: checked as the save would be; nothing is saved. */
  async review(workspaceSlug: string, personId: string | null, data: object): Promise<TTeamosPersonReview> {
    const url = `${this.url(workspaceSlug, personId ?? undefined)}?review=1`;
    const answer = await this.send<{ review: TTeamosPersonReview }>(personId ? "patch" : "post", url, data);
    return answer.review;
  }

  async addPerson(workspaceSlug: string, data: object): Promise<TTeamosProfile> {
    return this.send<TTeamosProfile>("post", this.url(workspaceSlug), data);
  }

  async cancelPlannedMove(workspaceSlug: string, personId: string): Promise<TTeamosProfile> {
    return this.send<TTeamosProfile>("delete", `${this.url(workspaceSlug, personId)}planned-move/`);
  }

  async changePerson(workspaceSlug: string, personId: string, data: object): Promise<TTeamosProfile> {
    return this.send<TTeamosProfile>("patch", this.url(workspaceSlug, personId), data);
  }
}
