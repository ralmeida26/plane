/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosAuditPage } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** The audit trail of a workspace (apps/api/plane/teamos/views.py, AuditEndpoint), for whoever may manage the set-up, and the instance admin. */
export class TeamosAuditService extends TeamosAPIService {
  /** One page, newest first: of one area ("chart"), from before a time when given, so many rows. */
  async getEntries(
    workspaceSlug: string,
    query: { area?: string; before?: string | null; limit?: number }
  ): Promise<TTeamosAuditPage> {
    const params = Object.fromEntries(
      Object.entries(query).filter(([, value]) => value !== null && value !== undefined)
    );
    return this.read<TTeamosAuditPage>(`/api/teamos/workspaces/${workspaceSlug}/audit/`, params);
  }
}
