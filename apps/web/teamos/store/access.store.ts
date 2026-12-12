/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { action, makeObservable, observable, runInAction } from "mobx";
import { computedFn } from "mobx-utils";
import { TeamosApiError, toTeamosError } from "@/teamos/services/api.service";
import { TeamosAccessService } from "@/teamos/services/access.service";
import type { TTeamosAccess, TTeamosPermission } from "@/teamos/types";

export interface ITeamosAccessStore {
  /** workspace slug -> what the signed-in person may do there */
  accessMap: Record<string, TTeamosAccess>;
  /** workspace slug -> why it could not be read */
  errorMap: Record<string, TeamosApiError>;
  getAccess: (workspaceSlug: string) => TTeamosAccess | undefined;
  getError: (workspaceSlug: string) => TeamosApiError | undefined;
  /** Whether the person may do this in the workspace; false until their access is read. */
  can: (workspaceSlug: string, permission: TTeamosPermission) => boolean;
  fetchAccess: (workspaceSlug: string) => Promise<TTeamosAccess>;
}

export class TeamosAccessStore implements ITeamosAccessStore {
  accessMap: Record<string, TTeamosAccess> = {};
  errorMap: Record<string, TeamosApiError> = {};
  service = new TeamosAccessService();

  constructor() {
    makeObservable(this, {
      accessMap: observable,
      errorMap: observable,
      fetchAccess: action,
    });
  }

  getAccess = computedFn((workspaceSlug: string) => this.accessMap[workspaceSlug]);

  getError = computedFn((workspaceSlug: string) => this.errorMap[workspaceSlug]);

  can = computedFn((workspaceSlug: string, permission: TTeamosPermission) => {
    return this.accessMap[workspaceSlug]?.permissions[permission] === true;
  });

  fetchAccess = async (workspaceSlug: string) => {
    try {
      const access = await this.service.getMyAccess(workspaceSlug);
      runInAction(() => {
        this.accessMap[workspaceSlug] = access;
        delete this.errorMap[workspaceSlug];
      });
      return access;
    } catch (error) {
      const failure = toTeamosError(error);
      runInAction(() => {
        this.errorMap[workspaceSlug] = failure;
      });
      throw failure;
    }
  };
}
