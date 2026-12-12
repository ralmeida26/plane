/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosInvitations, TTeamosResentInvitation } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** The workspace's invitations for Plane's Members settings (apps/api/plane/teamos/invitations.py), for an admin. */
export class TeamosInvitationsService extends TeamosAPIService {
  /** When each invitation was sent and expires. */
  async list(workspaceSlug: string): Promise<TTeamosInvitations> {
    return this.read<TTeamosInvitations>(`/api/teamos/workspaces/${workspaceSlug}/invitations/`);
  }

  /** "Resend invite": a new invitation to the same address, valid for its days again. */
  async resend(workspaceSlug: string, invitationId: string): Promise<TTeamosResentInvitation> {
    return this.send<TTeamosResentInvitation>(
      "post",
      `/api/teamos/workspaces/${workspaceSlug}/invitations/${invitationId}/resend/`
    );
  }
}
