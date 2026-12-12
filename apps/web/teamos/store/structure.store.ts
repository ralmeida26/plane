/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { action, makeObservable, observable, runInAction } from "mobx";
import { computedFn } from "mobx-utils";
import { TeamosApiError, toTeamosError } from "@/teamos/services/api.service";
import { TeamosStructureService } from "@/teamos/services/structure.service";
import type { TTeamosStructureMethod } from "@/teamos/services/structure.service";
import type { TTeamosStructure, TTeamosStructureChange } from "@/teamos/types";

export interface ITeamosStructureStore {
  /** workspace slug -> its levels, departments and roles */
  structureMap: Record<string, TTeamosStructure>;
  /** workspace slug -> why they could not be read */
  errorMap: Record<string, TeamosApiError>;
  getStructure: (workspaceSlug: string) => TTeamosStructure | undefined;
  getError: (workspaceSlug: string) => TeamosApiError | undefined;
  fetchStructure: (workspaceSlug: string) => Promise<TTeamosStructure>;
  /**
   * Changes the structure and keeps the new one the server answers with. A refusal is thrown as a
   * TeamosApiError with the reason, for the page to show; the structure stays as it was.
   */
  change: (
    workspaceSlug: string,
    method: TTeamosStructureMethod,
    path: string,
    data?: object
  ) => Promise<TTeamosStructureChange>;
}

export class TeamosStructureStore implements ITeamosStructureStore {
  structureMap: Record<string, TTeamosStructure> = {};
  errorMap: Record<string, TeamosApiError> = {};
  service = new TeamosStructureService();

  constructor() {
    makeObservable(this, {
      structureMap: observable,
      errorMap: observable,
      fetchStructure: action,
      change: action,
    });
  }

  getStructure = computedFn((workspaceSlug: string) => this.structureMap[workspaceSlug]);

  getError = computedFn((workspaceSlug: string) => this.errorMap[workspaceSlug]);

  fetchStructure = async (workspaceSlug: string) => {
    try {
      const structure = await this.service.getStructure(workspaceSlug);
      runInAction(() => {
        this.structureMap[workspaceSlug] = structure;
        delete this.errorMap[workspaceSlug];
      });
      return structure;
    } catch (error) {
      const failure = toTeamosError(error);
      runInAction(() => {
        this.errorMap[workspaceSlug] = failure;
      });
      throw failure;
    }
  };

  change = async (workspaceSlug: string, method: TTeamosStructureMethod, path: string, data: object = {}) => {
    const answer = await this.service.change(workspaceSlug, method, path, data);
    runInAction(() => {
      this.structureMap[workspaceSlug] = answer.structure;
    });
    return answer;
  };
}
