/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosChannel, TTeamosInbox, TTeamosNotificationPrefs } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** The TeamOS inbox (notify.py): the caller's own notifications and how they want to be told. */
export class TeamosNotificationsService extends TeamosAPIService {
  private base(workspaceSlug: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/notifications/`;
  }

  async inbox(workspaceSlug: string, options: { unread?: boolean; limit?: number } = {}): Promise<TTeamosInbox> {
    return this.read<TTeamosInbox>(this.base(workspaceSlug), {
      ...(options.unread ? { unread: "1" } : {}),
      ...(options.limit ? { limit: options.limit } : {}),
    });
  }

  /** Marks these as read, or all of them. */
  async markRead(
    workspaceSlug: string,
    which: { ids: string[] } | { all: true }
  ): Promise<{ marked: number; unread: number }> {
    return this.send("post", `${this.base(workspaceSlug)}read/`, which);
  }

  async prefs(workspaceSlug: string): Promise<TTeamosNotificationPrefs> {
    return this.read<TTeamosNotificationPrefs>(`${this.base(workspaceSlug)}prefs/`);
  }

  async setPrefs(
    workspaceSlug: string,
    change: { channel?: TTeamosChannel; muted?: string[] }
  ): Promise<TTeamosNotificationPrefs> {
    return this.send<TTeamosNotificationPrefs>("patch", `${this.base(workspaceSlug)}prefs/`, change);
  }
}

export const notificationsService = new TeamosNotificationsService();

/** The SWR key of the unread count the sidebar shows (sidebar-items.tsx); the Notifications page updates it. */
export const unreadKey = (workspaceSlug: string) => `TEAMOS_UNREAD_${workspaceSlug}`;
