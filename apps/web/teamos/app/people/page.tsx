/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { setToast } from "@plane/blocks/toast";
import { renderFormattedDate } from "@plane/utils";
import { PageHead } from "@/components/core/page-title";
import { PersonAvatar, StatusBadge } from "@/teamos/components/people/person-avatar";
import { PersonDialog, invited, member } from "@/teamos/components/people/person-dialog";
import { StructureTable, cell } from "@/teamos/components/structure/common";
import { useTeamosPeople } from "@/teamos/hooks/use-teamos";
import { toTeamosError } from "@/teamos/services/api.service";

/**
 * /:workspaceSlug/teamos/people: everyone in the company's org chart, with their role, department and
 * manager. The instance admin, who alone edits the org chart, adds people here, after a review of where they land.
 */
function PeoplePage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const router = useRouter();
  const { getPeople, getError, fetchPeople, cancelPlannedMove } = useTeamosPeople();
  useSWR(slug ? `TEAMOS_PEOPLE_${slug}` : null, () => fetchPeople(slug), {
    revalidateIfStale: false,
    revalidateOnFocus: false,
  });
  const people = getPeople(slug);
  const error = getError(slug);
  /** The add dialog, open, with who is chosen in it (from a parked login or an invitation), or null. */
  const [adding, setAdding] = useState<{ preset: string | null } | null>(null);
  const [find, setFind] = useState("");
  const words = find.trim().toLowerCase();
  const shown = (people?.people ?? []).filter(
    (p) => !words || [p.full_name, p.role?.name, p.department?.name].some((text) => text?.toLowerCase().includes(words))
  );
  const profile = (id: string) => `/${slug}/teamos/people/${id}/`;
  const day = (date: string) => renderFormattedDate(date) ?? date;
  const membersSettings = (
    <Link href={`/${slug}/settings/members`} className="text-accent-primary hover:underline">
      Plane&apos;s workspace settings (Members)
    </Link>
  );

  return (
    <>
      <PageHead title="People" />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex flex-col gap-2">
            <h1 className="text-h4-semibold text-primary">People</h1>
            <p className="max-w-2xl text-body-sm-regular text-secondary">
              Everyone in the company&apos;s org chart: their role, their department and who they report to.
            </p>
          </div>
          {people?.can_edit && (
            <Button
              variant="primary"
              size="sm"
              stretch="auto"
              label="Add a person"
              onClick={() => setAdding({ preset: null })}
            />
          )}
        </div>
        {!people && error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            The people could not be read: {error.message}
          </p>
        )}
        {!people && !error && <p className="text-body-sm-regular text-tertiary">Reading the people…</p>}
        {people && !people.me_id && (
          <p role="status" className="max-w-2xl text-body-sm-regular text-secondary">
            You are not in the org chart: you have no role, manager or team here. Whoever keeps the chart can add you.
          </p>
        )}
        {people && (
          <section aria-label="People in the chart" className="flex flex-col gap-3">
            <div className="max-w-xs">
              <InputField
                size="md"
                orientation="vertical"
                name="find"
                label="Find a person"
                placeholder="Name, role or department"
                value={find}
                onChange={(event) => setFind(event.target.value)}
              />
            </div>
            <StructureTable
              head={["Person", "Role", "Department", "Manager", "Start date"]}
              empty={words ? "Nobody matches." : "Nobody is in the chart yet."}
            >
              {shown.map((person) => (
                <tr key={person.id}>
                  <td className={cell}>
                    <span className="flex items-center gap-2">
                      <PersonAvatar person={person} size="sm" />
                      <Link href={profile(person.id)} className="font-medium hover:underline">
                        {person.full_name}
                      </Link>
                      <StatusBadge person={person} />
                    </span>
                  </td>
                  <td className={cell}>{person.role?.name ?? "—"}</td>
                  <td className={cell}>{person.department?.name ?? "—"}</td>
                  <td className={cell}>
                    {person.manager ? (
                      <Link href={profile(person.manager.id)} className="hover:underline">
                        {person.manager.full_name}
                      </Link>
                    ) : (
                      <span className="text-tertiary">No one</span>
                    )}
                  </td>
                  <td className={cell}>{renderFormattedDate(person.start_date) ?? person.start_date}</td>
                </tr>
              ))}
            </StructureTable>
          </section>
        )}
        {people?.can_edit && (
          <section aria-labelledby="people-planned" className="flex flex-col gap-3">
            <h2 id="people-planned" className="text-body-md-medium text-primary">
              Planned changes
            </h2>
            <StructureTable head={["Person", "Moves to", "On", ""]} empty="No role changes are waiting for their day.">
              {(people.planned_moves ?? []).map((move) => (
                <tr key={move.id}>
                  <td className={cell}>
                    <Link href={profile(move.person_id)} className="hover:underline">
                      {move.full_name}
                    </Link>
                  </td>
                  <td className={cell}>{[move.role_name, move.department_name].filter(Boolean).join(" in ")}</td>
                  <td className={cell}>{renderFormattedDate(move.effective_date) ?? move.effective_date}</td>
                  <td className={cell}>
                    <div className="flex justify-end">
                      <Button
                        variant="secondary"
                        size="sm"
                        stretch="auto"
                        label="Cancel"
                        aria-label={`Cancel the planned role change of ${move.full_name}`}
                        onClick={() =>
                          void cancelPlannedMove(slug, move.person_id).then(
                            () =>
                              setToast({
                                type: "success",
                                title: `Cancelled the planned role change of ${move.full_name}.`,
                              }),
                            (failure) =>
                              setToast({
                                type: "error",
                                title: "Not cancelled",
                                message: toTeamosError(failure).message,
                              })
                          )
                        }
                      />
                    </div>
                  </td>
                </tr>
              ))}
            </StructureTable>
          </section>
        )}
        {people?.can_edit && (
          <section aria-labelledby="people-parked" className="flex flex-col gap-3">
            <div className="flex flex-col gap-1">
              <h2 id="people-parked" className="text-body-md-medium text-primary">
                Parked logins
              </h2>
              <p className="max-w-2xl text-body-sm-regular text-secondary">
                Members of the workspace who are not in the chart: they can sign in to Plane, but have no place here. A
                login whose email is on someone&apos;s record is linked by itself, so these are the ones no record
                names.
              </p>
            </div>
            <StructureTable head={["Member", "Email", ""]} empty="None: every member is in the chart.">
              {(people.can_be_added ?? []).map((login) => (
                <tr key={login.user_id}>
                  <td className={cell}>{login.name}</td>
                  <td className={cell}>{login.email}</td>
                  <td className={cell}>
                    <div className="flex justify-end">
                      <Button
                        variant="secondary"
                        size="sm"
                        stretch="auto"
                        label="Add to the chart"
                        aria-label={`Add ${login.name} to the chart`}
                        onClick={() => setAdding({ preset: member(login.user_id) })}
                      />
                    </div>
                  </td>
                </tr>
              ))}
            </StructureTable>
          </section>
        )}
        {people?.can_edit && (
          <section aria-labelledby="people-invited" className="flex flex-col gap-3">
            <div className="flex flex-col gap-1">
              <h2 id="people-invited" className="text-body-md-medium text-primary">
                Invited, not joined yet
              </h2>
              <p className="max-w-2xl text-body-sm-regular text-secondary">
                People invited to the workspace who are not in the chart. Add them now, and their login is linked when
                they join. Invite someone in {membersSettings}.
              </p>
            </div>
            <StructureTable head={["Email", "Invited on", ""]} empty="Nobody is waiting to join.">
              {(people.invited ?? []).map((invitation) => (
                <tr key={invitation.email}>
                  <td className={cell}>{invitation.email}</td>
                  <td className={cell}>{day(invitation.sent_at)}</td>
                  <td className={cell}>
                    <div className="flex justify-end">
                      <Button
                        variant="secondary"
                        size="sm"
                        stretch="auto"
                        label="Add to the chart"
                        aria-label={`Add ${invitation.email} to the chart`}
                        onClick={() => setAdding({ preset: invited(invitation.email) })}
                      />
                    </div>
                  </td>
                </tr>
              ))}
            </StructureTable>
          </section>
        )}
        {people?.can_edit && (
          <PersonDialog
            workspaceSlug={slug}
            people={people}
            person={null}
            preset={adding?.preset ?? null}
            open={!!adding}
            onClose={() => setAdding(null)}
            onSaved={(added) => {
              setToast({ type: "success", title: `Added ${added.person.full_name} to the chart.` });
              router.push(profile(added.person.id));
            }}
          />
        )}
      </div>
    </>
  );
}

export default observer(PeoplePage);
