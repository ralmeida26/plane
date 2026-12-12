/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosInstanceAdmins } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** The workspace's members as Plane's Members settings need them (apps/api/plane/teamos/members.py). */
export class TeamosMembersService extends TeamosAPIService {
  /** The members who are instance admins: their role is locked, and they cannot be removed or leave. */
  async instanceAdmins(workspaceSlug: string): Promise<TTeamosInstanceAdmins> {
    return this.read<TTeamosInstanceAdmins>(`/api/teamos/workspaces/${workspaceSlug}/instance-admins/`);
  }
}
