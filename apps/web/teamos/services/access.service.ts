/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosAccess } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** What the signed-in person may do in a workspace. */
export class TeamosAccessService extends TeamosAPIService {
  async getMyAccess(workspaceSlug: string): Promise<TTeamosAccess> {
    return this.read<TTeamosAccess>(`/api/teamos/workspaces/${workspaceSlug}/me/`);
  }
}
