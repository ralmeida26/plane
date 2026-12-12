/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosStructure, TTeamosStructureChange } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

export type TTeamosStructureMethod = "post" | "patch" | "delete";

/** The levels, departments and roles of a workspace (apps/api/plane/teamos/structure.py). */
export class TeamosStructureService extends TeamosAPIService {
  async getStructure(workspaceSlug: string): Promise<TTeamosStructure> {
    return this.read<TTeamosStructure>(`/api/teamos/workspaces/${workspaceSlug}/structure/`);
  }

  /** A change under …/structure/ ("levels/", "roles/<id>/", …); the answer holds the whole new structure. */
  async change(
    workspaceSlug: string,
    method: TTeamosStructureMethod,
    path: string,
    data: object = {}
  ): Promise<TTeamosStructureChange> {
    return this.send<TTeamosStructureChange>(method, `/api/teamos/workspaces/${workspaceSlug}/structure/${path}`, data);
  }
}
