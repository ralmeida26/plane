/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR, { mutate } from "swr";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { RadioGroupField, RadioGroupFieldOption } from "@makeplane/propel/components/radio-group-field";
import { SwitchField } from "@makeplane/propel/components/switch-field";
import { setToast } from "@plane/blocks/toast";
import { calculateTimeAgo, renderFormattedDate, renderFormattedTime } from "@plane/utils";
import { PageHead } from "@/components/core/page-title";
import { plural } from "@/teamos/components/tasks/common";
import { toTeamosError } from "@/teamos/services/api.service";
import { notificationsService, unreadKey } from "@/teamos/services/notifications.service";
import type { TTeamosChannel, TTeamosNotification, TTeamosNotificationPrefs } from "@/teamos/types";

function NotificationRow({
  item,
  onRead,
}: {
  item: TTeamosNotification;
  onRead: (item: TTeamosNotification) => Promise<void>;
}) {
  const unread = item.read_at === null;
  const when = `${renderFormattedDate(item.created_at) ?? ""} ${renderFormattedTime(item.created_at)}`;
  return (
    <li
      aria-label={item.title}
      className={`flex items-start gap-3 rounded-md border border-subtle p-3 ${unread ? "bg-layer-2" : ""}`}
    >
      <span
        aria-hidden
        className={`mt-1.5 size-2 flex-shrink-0 rounded-full ${unread ? "bg-accent-primary" : "bg-transparent"}`}
      />
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <p className="text-body-xs-regular text-tertiary">
          {item.kind_label} · <time title={when}>{calculateTimeAgo(item.created_at)}</time>
          {unread && <span className="sr-only"> · unread</span>}
        </p>
        {item.link ? (
          <Link
            href={item.link}
            onClick={() => (unread ? void onRead(item) : undefined)}
            className="text-body-sm-medium text-primary hover:underline"
          >
            {item.title}
          </Link>
        ) : (
          <p className="text-body-sm-medium text-primary">{item.title}</p>
        )}
        {item.body && <p className="text-body-sm-regular text-secondary">{item.body}</p>}
      </div>
      {unread && (
        <Button variant="secondary" size="sm" stretch="auto" label="Mark as read" onClick={() => void onRead(item)} />
      )}
    </li>
  );
}

function Preferences({ slug }: { slug: string }) {
  const prefs = useSWR(slug ? `TEAMOS_NOTIFICATION_PREFS_${slug}` : null, () => notificationsService.prefs(slug), {
    revalidateOnFocus: false,
  });
  const p = prefs.data;
  const save = async (change: { channel?: TTeamosChannel; muted?: string[] }) => {
    try {
      const answer = await notificationsService.setPrefs(slug, change);
      await prefs.mutate(answer, { revalidate: false });
    } catch (failure) {
      setToast({ type: "error", title: "Not saved", message: toTeamosError(failure).message });
    }
  };
  const toggle = (current: TTeamosNotificationPrefs, key: string, on: boolean) =>
    save({ muted: on ? current.muted.filter((k) => k !== key) : [...current.muted, key] });

  return (
    <section aria-label="How you are told" className="flex max-w-2xl flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-body-md-medium text-primary">How you are told</h2>
        <p className="text-body-sm-regular text-secondary">
          Your own choice, in this workspace. Plane's Inbox keeps its own notifications, of changes people make in
          Plane's screens.
        </p>
      </div>
      {prefs.error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          Your preferences could not be read: {toTeamosError(prefs.error).message}
        </p>
      )}
      {p && (
        <>
          <RadioGroupField
            label="Where"
            name="channel"
            size="md"
            density="compact"
            value={p.channel}
            hint={p.email_note}
            onValueChange={(value) => void save({ channel: value as TTeamosChannel })}
          >
            {p.channels.map((c) => (
              <RadioGroupFieldOption key={c.key} value={c.key} label={c.label} />
            ))}
          </RadioGroupField>
          <div className="flex flex-col gap-3">
            <p className="text-body-sm-medium text-primary">What</p>
            {p.kinds.map((kind) => (
              <SwitchField
                key={kind.key}
                label={kind.label}
                description={kind.help}
                size="md"
                switchSize="sm"
                checked={kind.on}
                onCheckedChange={(on) => void toggle(p, kind.key, on)}
              />
            ))}
          </div>
        </>
      )}
    </section>
  );
}

/** /:workspaceSlug/teamos/notifications: the caller's TeamOS inbox, and how they want to be told. */
export default function TeamosNotificationsPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const [unreadOnly, setUnreadOnly] = useState(false);
  const inbox = useSWR(slug ? `TEAMOS_INBOX_${slug}_${unreadOnly ? "unread" : "all"}` : null, () =>
    notificationsService.inbox(slug, { unread: unreadOnly, limit: 200 })
  );

  const markRead = async (which: { ids: string[] } | { all: true }) => {
    try {
      const answer = await notificationsService.markRead(slug, which);
      await inbox.mutate();
      await mutate(unreadKey(slug), answer.unread, { revalidate: false });
    } catch (failure) {
      setToast({ type: "error", title: "Not marked as read", message: toTeamosError(failure).message });
    }
  };
  const data = inbox.data;

  return (
    <>
      <PageHead title="Notifications" />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <div className="flex flex-col gap-1">
          <h1 className="text-h4-semibold text-primary">Notifications</h1>
          <p className="max-w-xl text-body-sm-regular text-secondary">
            What TeamOS tells you: tasks given to you or taken from you, deadlines, escalations, mentions, a new task in
            your department's queue, and a new manager.
          </p>
        </div>

        <section aria-label="Inbox" className="flex max-w-3xl flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-body-sm-regular text-secondary">
              {data ? (data.unread ? `${plural(data.unread, "unread notification")}.` : "Nothing unread.") : ""}
            </p>
            <div className="flex items-center gap-4">
              <CheckboxField size="md" label="Unread only" checked={unreadOnly} onCheckedChange={setUnreadOnly} />
              {data && data.unread > 0 && (
                <Button
                  variant="secondary"
                  size="sm"
                  stretch="auto"
                  label="Mark all as read"
                  onClick={() => void markRead({ all: true })}
                />
              )}
            </div>
          </div>
          {inbox.error && (
            <p role="alert" className="text-body-sm-regular text-danger-primary">
              Your notifications could not be read: {toTeamosError(inbox.error).message}
            </p>
          )}
          {!data && !inbox.error && <p className="text-body-sm-regular text-tertiary">Reading your notifications…</p>}
          {data && data.notifications.length === 0 && (
            <p className="text-body-sm-regular text-tertiary">
              {unreadOnly ? "Nothing unread." : "No notifications yet."}
            </p>
          )}
          {data && data.notifications.length > 0 && (
            <ul className="flex flex-col gap-2">
              {data.notifications.map((item) => (
                <NotificationRow key={item.id} item={item} onRead={(one) => markRead({ ids: [one.id] })} />
              ))}
            </ul>
          )}
        </section>

        <Preferences slug={slug} />
      </div>
    </>
  );
}
