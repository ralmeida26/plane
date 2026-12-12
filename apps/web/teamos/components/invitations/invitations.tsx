/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * Invitations in Plane's Members settings: when each pending one expires, and "Resend invite" in its row's
 * menu (apps/web/components/workspace/settings/invitations-list-item.tsx, marked lines). An invitation is valid
 * for so many days, the server says how many (apps/api/plane/teamos/invitations.py); an expired one can no
 * longer be accepted and is removed by a scheduled job within minutes.
 */

import { useEffect, useRef } from "react";
import useSWR, { mutate } from "swr";
import { MailOutline } from "@makeplane/propel/icons";
import type { TContextMenuItem } from "@plane/blocks/context-menu";
import { setToast } from "@plane/blocks/toast";
import { useMember } from "@/hooks/store/use-member";
import { toTeamosError } from "@/teamos/services/api.service";
import { TeamosInvitationsService } from "@/teamos/services/invitations.service";
import type { TTeamosPendingInvitation } from "@/teamos/types";

const service = new TeamosInvitationsService();
const HOUR = 3_600_000;
const DAY = 24 * HOUR;
const keyOf = (workspaceSlug: string) => `TEAMOS_INVITATIONS_${workspaceSlug}`;

export const TEAMOS_RESEND_INVITE = "Resend invite";

/** The workspace's invitations with when each expires, read once for all the rows of the page. */
export function useTeamosInvitations(workspaceSlug: string) {
  return useSWR(workspaceSlug ? keyOf(workspaceSlug) : null, () => service.list(workspaceSlug), {
    revalidateOnFocus: false,
  });
}

/** "Expires in 6 days", "Expires in 5 hours" or "Expired". */
export function expiryText(invitation: TTeamosPendingInvitation, now: number = Date.now()): string {
  const left = new Date(invitation.expires_at).getTime() - now;
  if (invitation.expired || left <= 0) return "Expired";
  const hours = Math.ceil(left / HOUR);
  if (hours <= 24) return `Expires in ${hours} ${hours === 1 ? "hour" : "hours"}`;
  return `Expires in ${Math.ceil(left / DAY)} days`;
}

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

/** When one pending invitation expires, next to its "Pending" badge; when it was sent, in its tooltip. */
export function TeamosInvitationExpiry({
  workspaceSlug,
  invitationId,
}: {
  workspaceSlug: string;
  invitationId: string;
}) {
  const { data, mutate: reload } = useTeamosInvitations(workspaceSlug);
  const invitation = data?.invitations.find((row) => row.id === invitationId);
  // A row the list does not have yet: somebody was just invited. Read the list again, once.
  const asked = useRef(false);
  useEffect(() => {
    if (data && !invitation && !asked.current) {
      asked.current = true;
      void reload();
    }
  }, [data, invitation, reload]);
  if (!invitation) return null;
  const text = expiryText(invitation);
  const expired = text === "Expired";
  const title = expired
    ? `Sent ${when(invitation.sent_at)}. Expired ${when(invitation.expires_at)}: it can no longer be accepted, and it is removed shortly. Resend invite sends a new one.`
    : `Sent ${when(invitation.sent_at)}. Valid until ${when(invitation.expires_at)}.`;
  return (
    <span
      data-teamos-invitation-expiry={expired ? "expired" : "valid"}
      className={expired ? "font-medium whitespace-nowrap text-danger-primary" : "whitespace-nowrap text-tertiary"}
      title={title}
    >
      {text}
    </span>
  );
}

/** Sends an invitation again, says how it went, and reads Plane's list and ours again: the earlier one is gone. */
export function useTeamosResendInvite() {
  const {
    workspace: { fetchWorkspaceMemberInvitations },
  } = useMember();
  return async (workspaceSlug: string, invitationId: string) => {
    try {
      const answer = await service.resend(workspaceSlug, invitationId);
      setToast({ type: "success", title: "Invitation sent again", message: answer.message });
    } catch (error) {
      setToast({ type: "error", title: "Invitation not sent again", message: toTeamosError(error).message });
    }
    await Promise.allSettled([fetchWorkspaceMemberInvitations(workspaceSlug), mutate(keyOf(workspaceSlug))]);
  };
}

/** The "Resend invite" row of a pending invitation's menu, for an admin. */
export function teamosResendInviteItem(shouldRender: boolean, action: () => void): TContextMenuItem {
  return { key: "teamos-resend-invite", action, title: TEAMOS_RESEND_INVITE, icon: MailOutline, shouldRender };
}
