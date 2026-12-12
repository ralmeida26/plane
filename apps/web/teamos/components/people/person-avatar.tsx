/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import Link from "next/link";
import { Avatar } from "@makeplane/propel/components/avatar";
import type { AvatarSize } from "@makeplane/propel/components/avatar";
import { Badge } from "@makeplane/propel/components/badge";
import { getFileURL, renderFormattedDate } from "@plane/utils";
import type { TTeamosPerson, TTeamosPersonCard } from "@/teamos/types";

const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");

/** A person's picture: their Plane login's profile picture, else their initials, as Plane draws members. */
export function PersonAvatar({
  person,
  size = "md",
}: {
  person: { full_name: string; image_url: string | null };
  size?: AvatarSize;
}) {
  return (
    <Avatar
      size={size}
      src={person.image_url ? getFileURL(person.image_url) : undefined}
      alt={`Picture of ${person.full_name}`}
      fallback={initials(person.full_name)}
    />
  );
}

/** A person as a line of a list: picture, name (a link to their profile) and role. */
export function PersonLine({ workspaceSlug, person }: { workspaceSlug: string; person: TTeamosPersonCard }) {
  return (
    <li className="flex items-center gap-3 py-2">
      <PersonAvatar person={person} size="md" />
      <div className="flex min-w-0 flex-col">
        <Link
          href={`/${workspaceSlug}/teamos/people/${person.id}/`}
          className="truncate text-body-sm-medium text-primary hover:underline"
        >
          {person.full_name}
        </Link>
        <span className="truncate text-body-xs-regular text-tertiary">
          {[person.role?.name, person.department?.name].filter(Boolean).join(" · ")}
        </span>
      </div>
    </li>
  );
}

/** What a list or a profile says about someone who is not in the chart today. */
export function StatusBadge({ person }: { person: TTeamosPerson }) {
  const day = (date: string | null) => (date ? (renderFormattedDate(date) ?? date) : "");
  if (person.status === "upcoming")
    return <Badge variant="neutral" size="sm" label={`Starts ${day(person.start_date)}`} />;
  if (person.status === "left") return <Badge variant="neutral" size="sm" label={`Left ${day(person.end_date)}`} />;
  // In the chart until the day before their end date.
  if (person.end_date) return <Badge variant="neutral" size="sm" label={`Leaves ${day(person.end_date)}`} />;
  return null;
}
