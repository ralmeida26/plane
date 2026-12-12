/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Button } from "@makeplane/propel/components/button";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { renderFormattedDate } from "@plane/utils";
import { useTeamosPeople } from "@/teamos/hooks/use-teamos";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosPeople, TTeamosPerson, TTeamosPersonReview, TTeamosProfile } from "@/teamos/types";

/** "Reports to": as the role map says, unless the person has their own reporting role. */
const MAP = "map";

type TForm = {
  userId: string | null;
  name: string;
  roleId: string | null;
  reportsTo: string;
  startDate: string;
  /** Changing: the day a new role takes effect; a later day keeps it as a planned change. */
  effectiveDate: string;
  /** Changing: the first day they are no longer in the chart; "" while they stay. */
  endDate: string;
};

type TPersonDialogProps = {
  workspaceSlug: string;
  /** The list's answer: its roles, members who can be added, and today. */
  people: TTeamosPeople;
  /** The person to change; null to add someone. */
  person: TTeamosPerson | null;
  open: boolean;
  onClose: () => void;
  onSaved: (profile: TTeamosProfile) => void;
};

/**
 * Add a person, or change one, in two steps: the form, then the review, which shows where they land
 * and who their manager will be before anything is saved. A refusal shows its reason in the dialog.
 */
export function PersonDialog({ workspaceSlug, people, person, open, onClose, onSaved }: TPersonDialogProps) {
  const { review: reviewChange, save } = useTeamosPeople();
  const roles = people.roles ?? [];
  const candidates = people.can_be_added ?? [];
  const blank: TForm = {
    userId: null,
    name: "",
    roleId: null,
    reportsTo: MAP,
    startDate: people.today,
    effectiveDate: people.today,
    endDate: "",
  };
  const [form, setForm] = useState<TForm>(blank);
  const [review, setReview] = useState<TTeamosPersonReview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setReview(null);
    setError(null);
    setForm(
      person
        ? {
            userId: null,
            name: person.full_name,
            roleId: person.role?.id ?? null,
            reportsTo: person.reports_to_role_id ?? MAP,
            startDate: person.start_date,
            effectiveDate: people.today,
            endDate: person.end_date ?? "",
          }
        : blank
    );
    // The form is filled only when the dialog opens (or opens for someone else): reading the profile again
    // in the background gives a new object, and must not wipe what is being typed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, person?.id]);

  const set = (part: Partial<TForm>) => setForm((now) => ({ ...now, ...part }));
  const role = roles.find((r) => r.id === form.roleId);
  const roleMapsTo = roles.find((r) => r.id === role?.reports_to_role_id);
  const above = role ? roles.filter((r) => r.level.rank < role.level.rank) : [];
  const reportsTo = form.reportsTo === MAP ? null : form.reportsTo;
  const moving = !!person && (form.roleId !== (person.role?.id ?? null) || reportsTo !== person.reports_to_role_id);
  const endChanged = !!person && form.endDate !== (person.end_date ?? "");

  /** The request: for a change, only what differs from the person as they are. */
  const body = (): Record<string, unknown> => {
    if (!person) {
      return {
        user_id: form.userId,
        full_name: form.name.trim(),
        role_id: form.roleId,
        reports_to_role_id: reportsTo,
        start_date: form.startDate,
      };
    }
    const out: Record<string, unknown> = {};
    if (form.name.trim() !== person.full_name) out.full_name = form.name.trim();
    if (form.roleId !== (person.role?.id ?? null)) out.role_id = form.roleId;
    if (reportsTo !== person.reports_to_role_id || out.role_id) out.reports_to_role_id = reportsTo;
    if (form.startDate !== person.start_date) out.start_date = form.startDate;
    if (moving) out.effective_date = form.effectiveDate;
    if (endChanged) out.end_date = form.endDate || null;
    return out;
  };

  const check = () => {
    if (!person && !form.userId) throw new Error("Choose who to add.");
    if (!form.name.trim()) throw new Error("Type a name for the person.");
    // Someone whose role was retired after they left keeps no role until they are given one.
    if (!form.roleId && (!person || person.role)) throw new Error("Choose the person's role.");
    if (!form.startDate) throw new Error("Choose the person's start date.");
  };

  const run = async (step: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await step();
    } catch (failure) {
      setError(toTeamosError(failure).message);
    } finally {
      setBusy(false);
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      if (!review) {
        check();
        setReview(await reviewChange(workspaceSlug, person?.id ?? null, body()));
        return;
      }
      const profile = await save(workspaceSlug, person?.id ?? null, body());
      onSaved(profile);
      onClose();
    });
  };

  const title = person ? `Change ${person.full_name}` : "Add a person to the chart";
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => {
        if (!isOpen) onClose();
      }}
    >
      <DialogContent size="md">
        <form onSubmit={submit} className="flex min-h-0 flex-1 flex-col">
          <DialogMain>
            <DialogHeader>
              <DialogHeading>
                <DialogTitle>{review ? `Review: ${form.name.trim()}` : title}</DialogTitle>
              </DialogHeading>
            </DialogHeader>
            <DialogBody tabIndex={0}>
              <div className="flex flex-col gap-4">
                {review ? (
                  <Review review={review} startDate={form.startDate} adding={!person} endChanged={endChanged} />
                ) : (
                  <>
                    {!person &&
                      (candidates.length ? (
                        <SelectField<string>
                          label="Member of the workspace"
                          hint="Members who are not in the chart yet. Invite someone in Plane's workspace settings (Members) first."
                          size="md"
                          placeholder="Choose a member"
                          value={form.userId}
                          onValueChange={(value) => {
                            const chosen = candidates.find((c) => c.user_id === value);
                            set({ userId: value, name: form.name.trim() ? form.name : (chosen?.name ?? "") });
                          }}
                          options={candidates.map((c) => ({ value: c.user_id, label: `${c.name} (${c.email})` }))}
                        />
                      ) : (
                        <p className="text-body-sm-regular text-secondary">
                          Every member of the workspace is in the chart. Invite someone in Plane&apos;s workspace
                          settings (Members); once they have joined, add them here.
                        </p>
                      ))}
                    <InputField
                      size="lg"
                      orientation="vertical"
                      name="full_name"
                      label="Name in the chart"
                      required
                      value={form.name}
                      onChange={(event) => set({ name: event.target.value })}
                    />
                    <SelectField<string>
                      label="Role"
                      size="md"
                      placeholder="Choose a role"
                      value={form.roleId}
                      onValueChange={(value) => set({ roleId: value, reportsTo: MAP })}
                      options={roles
                        // A deactivated role is kept by those who hold it, and given to nobody new.
                        .filter((r) => r.is_active !== false || r.id === person?.role?.id)
                        .map((r) => ({ value: r.id, label: `${r.name} · ${r.department.name}` }))}
                    />
                    <SelectField<string>
                      label="Reports to"
                      hint="Only roles on a higher level. Leave it to the role map unless this person is the exception."
                      size="md"
                      value={above.some((r) => r.id === form.reportsTo) ? form.reportsTo : MAP}
                      onValueChange={(value) => set({ reportsTo: value ?? MAP })}
                      options={[
                        {
                          value: MAP,
                          label: roleMapsTo ? `As the role map: ${roleMapsTo.name}` : "As the role map: no one",
                        },
                        ...above.map((r) => ({ value: r.id, label: `${r.name} · ${r.department.name}` })),
                      ]}
                    />
                    <InputField
                      size="lg"
                      orientation="vertical"
                      name="start_date"
                      type="date"
                      label="Start date"
                      description="The day they join the chart. Until then they are listed as starting later."
                      required
                      value={form.startDate}
                      onChange={(event) => set({ startDate: event.target.value })}
                    />
                    {moving && (
                      <InputField
                        size="lg"
                        orientation="vertical"
                        name="effective_date"
                        type="date"
                        label="Effective date"
                        description="The day the new role starts. A later day is kept as a planned change, made on that day."
                        required
                        value={form.effectiveDate}
                        onChange={(event) => set({ effectiveDate: event.target.value })}
                      />
                    )}
                    {person && (
                      <InputField
                        size="lg"
                        orientation="vertical"
                        name="end_date"
                        type="date"
                        label="Leaves on"
                        description="The first day they are no longer in the chart. Leave it empty while they stay; empty it to withdraw the date, or to bring back someone who has left."
                        value={form.endDate}
                        onChange={(event) => set({ endDate: event.target.value })}
                      />
                    )}
                  </>
                )}
                {error && (
                  <p role="alert" className="text-body-sm-regular text-danger-primary">
                    {error}
                  </p>
                )}
              </div>
            </DialogBody>
          </DialogMain>
          <DialogActions>
            {review ? (
              <Button variant="secondary" size="md" stretch="auto" onClick={() => setReview(null)} label="Back" />
            ) : (
              <Button variant="secondary" size="md" stretch="auto" onClick={onClose} label="Cancel" />
            )}
            <Button
              variant="primary"
              size="md"
              stretch="auto"
              type="submit"
              loading={busy}
              disabled={!person && !review && candidates.length === 0}
              label={review ? (person ? "Save the change" : "Add the person") : "Review"}
            />
          </DialogActions>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** The review step: where the person lands, who their manager will be, and when. */
function Review({
  review,
  startDate,
  adding,
  endChanged,
}: {
  review: TTeamosPersonReview;
  startDate: string;
  adding: boolean;
  endChanged: boolean;
}) {
  const day = (date: string) => renderFormattedDate(date) ?? date;
  const rows: [string, string][] = [
    ["Role", review.role?.name ?? "—"],
    ["Level", review.level?.name ?? "—"],
    ["Department", review.department ? review.department.path.join(" › ") : "—"],
    ["Reports to", review.reports_to_role?.name ?? "No one"],
    ["Manager", review.manager ? `${review.manager.full_name} (${review.manager.role})` : "No one yet"],
  ];
  if (adding) rows.push(["Joins the chart", review.starts_on ? day(startDate) : "Today, once you add them"]);
  if (!adding && review.moving && review.effective_date)
    rows.push(["Takes effect", review.applies_now ? "Now" : `${day(review.effective_date)}, as a planned change`]);
  if (endChanged)
    rows.push(["Leaves on", review.end_date ? day(review.end_date) : "No end date: they stay in the chart"]);
  return (
    <div className="flex flex-col gap-3">
      {!adding && !review.moving && (
        <p className="text-body-sm-regular text-secondary">Their place in the chart stays as it is.</p>
      )}
      <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-2 text-body-sm-regular">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-tertiary">{label}</dt>
            <dd className="text-primary">{value}</dd>
          </div>
        ))}
      </dl>
      {review.notes.length > 0 && (
        <ul className="list-disc pl-5 text-body-sm-regular text-secondary">
          {review.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
