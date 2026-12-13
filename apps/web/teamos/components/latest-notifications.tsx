/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import Link from "next/link";
import useSWR from "swr";
import { calculateTimeAgo } from "@plane/utils";
import { plural } from "@/teamos/components/tasks/common";
import { toTeamosError } from "@/teamos/services/api.service";
import { notificationsService } from "@/teamos/services/notifications.service";

/** The TeamOS home's few newest notifications, as test-plane's home showed them, and the way to all of them. */
export function LatestNotifications({ workspaceSlug }: { workspaceSlug: string }) {
  const inbox = useSWR(`TEAMOS_LATEST_${workspaceSlug}`, () => notificationsService.inbox(workspaceSlug, { limit: 5 }));
  const all = `/${workspaceSlug}/teamos/notifications/`;
  if (inbox.error)
    return (
      <p role="alert" className="text-body-sm-regular text-danger-primary">
        Your notifications could not be read: {toTeamosError(inbox.error).message}
      </p>
    );
  if (!inbox.data) return <p className="text-body-sm-regular text-tertiary">Reading your notifications…</p>;
  const { unread, notifications } = inbox.data;
  return (
    <div className="flex flex-col gap-2">
      <p className="text-body-sm-regular text-secondary">
        {unread ? `${plural(unread, "unread notification")}.` : "Nothing unread."}{" "}
        <Link href={all} className="text-accent-primary hover:underline">
          All notifications
        </Link>
      </p>
      {notifications.length > 0 && (
        <ul className="flex flex-col gap-1">
          {notifications.map((item) => (
            <li key={item.id} className="text-body-sm-regular text-primary">
              <span className={item.read_at ? "" : "text-body-sm-medium"}>{item.title}</span>{" "}
              <span className="text-tertiary">· {calculateTimeAgo(item.created_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
