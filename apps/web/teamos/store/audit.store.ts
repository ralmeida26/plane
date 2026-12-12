/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { action, makeObservable, observable, runInAction } from "mobx";
import { computedFn } from "mobx-utils";
import { TeamosApiError, toTeamosError } from "@/teamos/services/api.service";
import { TeamosAuditService } from "@/teamos/services/audit.service";
import type { TTeamosAuditPage } from "@/teamos/types";

/** Structure › Logs: so many of the newest changes to the chart at a time. */
export const CHART_LOG_PAGE = 20;

export interface ITeamosAuditStore {
  /** workspace slug -> the changes to its chart read so far, newest first, and where the next page starts */
  chartLogMap: Record<string, TTeamosAuditPage>;
  /** workspace slug -> why its changes could not be read */
  errorMap: Record<string, TeamosApiError>;
  getChartLog: (workspaceSlug: string) => TTeamosAuditPage | undefined;
  getError: (workspaceSlug: string) => TeamosApiError | undefined;
  /** Reads the newest changes again; with more, the page below those already read. */
  fetchChartLog: (workspaceSlug: string, more?: boolean) => Promise<TTeamosAuditPage>;
}

export class TeamosAuditStore implements ITeamosAuditStore {
  chartLogMap: Record<string, TTeamosAuditPage> = {};
  errorMap: Record<string, TeamosApiError> = {};
  service = new TeamosAuditService();

  constructor() {
    makeObservable(this, { chartLogMap: observable, errorMap: observable, fetchChartLog: action });
  }

  getChartLog = computedFn((workspaceSlug: string) => this.chartLogMap[workspaceSlug]);

  getError = computedFn((workspaceSlug: string) => this.errorMap[workspaceSlug]);

  fetchChartLog = async (workspaceSlug: string, more = false) => {
    const before = more ? this.chartLogMap[workspaceSlug]?.next_before : null;
    try {
      const page = await this.service.getEntries(workspaceSlug, { area: "chart", limit: CHART_LOG_PAGE, before });
      runInAction(() => {
        const earlier = more ? (this.chartLogMap[workspaceSlug]?.entries ?? []) : [];
        this.chartLogMap[workspaceSlug] = { entries: [...earlier, ...page.entries], next_before: page.next_before };
        delete this.errorMap[workspaceSlug];
      });
      return this.chartLogMap[workspaceSlug];
    } catch (error) {
      const failure = toTeamosError(error);
      runInAction(() => {
        this.errorMap[workspaceSlug] = failure;
      });
      throw failure;
    }
  };
}
