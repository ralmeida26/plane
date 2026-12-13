/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import type { ReactNode } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { renderFormattedDate } from "@plane/utils";
import { PageHead } from "@/components/core/page-title";
import { PersonAvatar, PersonLine, StatusBadge } from "@/teamos/components/people/person-avatar";
import { PersonDialog } from "@/teamos/components/people/person-dialog";
import { StructureTable, cell } from "@/teamos/components/structure/common";
import { useTeamosPeople } from "@/teamos/hooks/use-teamos";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosPersonCard } from "@/teamos/types";

/**
 * /:workspaceSlug/teamos/people/:personId: a person's profile: their picture, where they sit in the
 * chart, who they report to, who reports to them, and their department. The instance admin, who alone edits
 * the org chart, changes them here, after a review.
 */
function ProfilePage() {
  const { workspaceSlug, personId } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const id = personId?.toString() ?? "";
  const { getProfile, getError, fetchProfile, getPeople, fetchPeople, cancelPlannedMove } = useTeamosPeople();
  useSWR(slug && id ? `TEAMOS_PERSON_${id}` : null, () => fetchProfile(slug, id), {
    revalidateIfStale: false,
    revalidateOnFocus: false,
  });
  const profile = getProfile(id);
  const error = getError(id);
  // The edit form takes its roles from the list.
  useSWR(slug && profile?.can_edit ? `TEAMOS_PEOPLE_${slug}` : null, () => fetchPeople(slug), {
    revalidateIfStale: false,
    revalidateOnFocus: false,
  });
  const people = getPeople(slug);
  const [editing, setEditing] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const link = (person: TTeamosPersonCard) => (
    <Link href={`/${slug}/teamos/people/${person.id}/`} className="hover:underline">
      {person.full_name}
    </Link>
  );

  if (!profile) {
    return (
      <div className="flex flex-col gap-3 p-6">
        {error ? (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            This profile could not be read: {error.message}
          </p>
        ) : (
          <p className="text-body-sm-regular text-tertiary">Reading the profile…</p>
        )}
        <Link href={`/${slug}/teamos/people/`} className="text-body-sm-regular text-accent-primary hover:underline">
          All people
        </Link>
      </div>
    );
  }

  const { person, planned_move: planned, history } = profile;
  const day = (date: string) => renderFormattedDate(date) ?? date;
  const cancel = async () => {
    setCancelling(true);
    try {
      await cancelPlannedMove(slug, person.id);
      setToast({ type: "success", title: `Cancelled the planned role change of ${person.full_name}.` });
    } catch (failure) {
      setToast({ type: "error", title: "Not cancelled", message: toTeamosError(failure).message });
    } finally {
      setCancelling(false);
    }
  };
  const facts: [string, ReactNode][] = [
    ["Role", person.role?.name ?? "—"],
    ["Level", person.level?.name ?? "—"],
    ["Department", profile.department_path.length ? profile.department_path.join(" › ") : "—"],
    ["Reports to", person.reporting_role?.name ?? "No one: the top of the chart"],
    ["Manager", person.manager ? link(person.manager) : "No one"],
    ["Start date", day(person.start_date)],
  ];
  if (person.end_date) facts.push([person.status === "left" ? "Left on" : "Leaves on", day(person.end_date)]);
  if (person.email) facts.push(["Email", person.email]);
  const account = {
    linked: person.login ?? "Linked",
    gone: "No longer a member of the workspace",
    // The email shows only to editors and to the person themself.
    waiting: person.email ? `Linked when ${person.email} joins the workspace` : "Linked when they join the workspace",
    none: "None",
  }[person.login_state];
  facts.push(["Plane account", account]);

  return (
    <>
      <PageHead title={person.full_name} />
      <div className="flex size-full flex-col gap-8 overflow-y-auto p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-center gap-4">
            <PersonAvatar person={person} size="3xl" />
            <div className="flex flex-col gap-1">
              <h1 className="flex items-center gap-2 text-h4-semibold text-primary">
                {person.full_name}
                <StatusBadge person={person} />
              </h1>
              <p className="text-body-sm-regular text-secondary">
                {[person.role?.name, person.department?.name].filter(Boolean).join(" · ")}
              </p>
            </div>
          </div>
          {profile.can_edit && (
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Change"
              aria-label={`Change ${person.full_name}`}
              disabled={!people}
              onClick={() => setEditing(true)}
            />
          )}
        </div>
        {planned && (
          <div
            role="status"
            className="flex max-w-2xl flex-wrap items-center justify-between gap-3 rounded-md border border-subtle bg-layer-1 px-3 py-2"
          >
            <p className="text-body-sm-regular text-primary">
              Planned: moves to {planned.role_name ?? "a new role"}
              {planned.department_name ? ` in ${planned.department_name}` : ""} on {day(planned.effective_date)}.
            </p>
            {profile.can_edit && (
              <Button
                variant="secondary"
                size="sm"
                stretch="auto"
                label="Cancel the planned change"
                loading={cancelling}
                onClick={() => void cancel()}
              />
            )}
          </div>
        )}
        <section aria-labelledby="profile-place" className="flex max-w-2xl flex-col gap-3">
          <h2 id="profile-place" className="text-body-md-medium text-primary">
            In the chart
          </h2>
          <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 text-body-sm-regular">
            {facts.map(([label, value]) => (
              <div key={label} className="contents">
                <dt className="text-tertiary">{label}</dt>
                <dd className="text-primary">{value}</dd>
              </div>
            ))}
          </dl>
        </section>
        <div className="grid max-w-4xl gap-8 md:grid-cols-2">
          <PeopleList
            id="profile-reports"
            title="Reports to them"
            empty="Nobody reports to them."
            slug={slug}
            people={profile.reports}
          />
          <PeopleList
            id="profile-team"
            title={person.department ? `Also in ${person.department.name}` : "Their department"}
            empty="Nobody else is in this department."
            slug={slug}
            people={profile.team}
          />
        </div>
        {history && (
          <section aria-labelledby="profile-history" className="flex max-w-4xl flex-col gap-3">
            <h2 id="profile-history" className="text-body-md-medium text-primary">
              History
            </h2>
            <StructureTable head={["Date", "Change", "Role", "Department", "Changed by"]} empty="No history yet.">
              {history.map((entry) => (
                <tr key={entry.id} className={entry.state === "cancelled" ? "text-tertiary" : undefined}>
                  <td className={cell}>{day(entry.effective_date)}</td>
                  <td className={cell}>
                    {entry.change}
                    {entry.state === "planned" && " (planned)"}
                    {entry.state === "cancelled" && " (cancelled)"}
                  </td>
                  <td className={cell}>{entry.role_name ?? "—"}</td>
                  <td className={cell}>{entry.department_name ?? "—"}</td>
                  <td className={cell}>{entry.changed_by}</td>
                </tr>
              ))}
            </StructureTable>
          </section>
        )}
      </div>
      {people && (
        <PersonDialog
          workspaceSlug={slug}
          people={people}
          person={person}
          open={editing}
          onClose={() => setEditing(false)}
          onSaved={(saved) => setToast({ type: "success", title: `Saved the changes to ${saved.person.full_name}.` })}
        />
      )}
    </>
  );
}

function PeopleList({
  id,
  title,
  empty,
  slug,
  people,
}: {
  id: string;
  title: string;
  empty: string;
  slug: string;
  people: TTeamosPersonCard[];
}) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-2">
      <h2 id={id} className="text-body-md-medium text-primary">
        {title}
      </h2>
      {people.length ? (
        <ul className="divide-y divide-subtle">
          {people.map((person) => (
            <PersonLine key={person.id} workspaceSlug={slug} person={person} />
          ))}
        </ul>
      ) : (
        <p className="text-body-sm-regular text-tertiary">{empty}</p>
      )}
    </section>
  );
}

export default observer(ProfilePage);
