/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import { Badge } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { useTeamosStructure } from "@/teamos/hooks/use-teamos";
import type { TTeamosRole, TTeamosStructure } from "@/teamos/types";
import { RowActions, StructureDialog, StructureTable, cell, levelWords, useStructureChange } from "./common";
import { RoleLines } from "./role-lines";

const NONE = "none";

/** How Structure › Roles shows the roles: as reporting lines, or as a list (where an editor changes them). */
export type TRolesView = "lines" | "list";

/**
 * Structure › Roles: the job titles, each in one department on one level, reporting to one other role,
 * as reporting lines or as a list.
 */
export const StructureRoles = observer(function StructureRoles({
  workspaceSlug,
  structure,
  view,
  onView,
}: {
  workspaceSlug: string;
  structure: TTeamosStructure;
  view: TRolesView;
  onView: (view: TRolesView) => void;
}) {
  const run = useStructureChange(workspaceSlug);
  const [editing, setEditing] = useState<TTeamosRole | "new" | null>(null);
  const { roles, departments, levels, can_edit: canEdit } = structure;
  const words = levelWords(structure.terms);
  const departmentName = (id: string) => departments.find((d) => d.id === id)?.name ?? "";
  const levelName = (id: string) => levels.find((level) => level.id === id)?.name ?? "";
  const roleName = (id: string | null) => roles.find((role) => role.id === id)?.name;
  const ready = levels.length > 0 && departments.length > 0;

  return (
    <section aria-labelledby="structure-roles" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-col gap-1">
          <h2 id="structure-roles" className="text-body-md-medium text-primary">
            Roles
          </h2>
          <p className="text-body-sm-regular text-secondary">
            A role is a job title in one department, on one {words.level}, reporting to a role on a higher {words.level}
            .
          </p>
        </div>
        {canEdit && (
          <div className="flex items-center gap-2">
            {!ready && (
              <span className="text-body-sm-regular text-tertiary">Add {words.a} and a department first.</span>
            )}
            <Button
              variant="primary"
              size="sm"
              stretch="auto"
              label="Add a role"
              disabled={!ready}
              onClick={() => setEditing("new")}
            />
          </div>
        )}
      </div>
      <div role="group" aria-label="How to show the roles" className="flex gap-1">
        {(
          [
            ["lines", "Reporting lines"],
            ["list", "List"],
          ] as const
        ).map(([value, label]) => (
          <Button
            key={value}
            variant={view === value ? "primary" : "secondary"}
            size="sm"
            stretch="auto"
            label={label}
            aria-pressed={view === value}
            onClick={() => onView(value)}
          />
        ))}
      </div>
      {view === "lines" && <RoleLines workspaceSlug={workspaceSlug} structure={structure} />}
      {view === "list" && (
        <StructureTable
          head={[
            "Role",
            "Department",
            words.Level,
            "Reports to",
            "Members",
            "Held by",
            "Acting holder",
            ...(canEdit ? [""] : []),
          ]}
          empty="No roles yet."
        >
          {roles.map((role) => (
            <tr key={role.id}>
              <td className={cell}>
                <span className="flex items-center gap-2">
                  {role.name}
                  {role.is_lead && <Badge variant="brand" size="sm" label="Lead role" />}
                  {!role.is_active && <Badge variant="neutral" size="sm" label="Inactive" />}
                </span>
                {role.description && (
                  <span className="block text-body-xs-regular text-tertiary">{role.description}</span>
                )}
              </td>
              <td className={cell}>{departmentName(role.department_id)}</td>
              <td className={cell}>{levelName(role.level_id)}</td>
              <td className={cell}>{roleName(role.reports_to_role_id) ?? "No one"}</td>
              <td className={cell}>{role.member_count}</td>
              <td className={cell}>
                {role.holders.length ? (
                  role.holders.map((person) => person.full_name).join(", ")
                ) : (
                  <span className="text-tertiary">Vacant</span>
                )}
              </td>
              <td className={cell}>{role.acting_person?.full_name ?? "—"}</td>
              {canEdit && (
                <td className={cell}>
                  <RowActions>
                    <Button
                      variant="secondary"
                      size="sm"
                      stretch="auto"
                      label="Edit"
                      aria-label={`Edit the role ${role.name}`}
                      onClick={() => setEditing(role)}
                    />
                    <Button
                      variant="secondary"
                      size="sm"
                      stretch="auto"
                      label={role.is_active ? "Deactivate" : "Reactivate"}
                      aria-label={`${role.is_active ? "Deactivate" : "Reactivate"} the role ${role.name}`}
                      onClick={() =>
                        void run(
                          "patch",
                          `roles/${role.id}/`,
                          { is_active: !role.is_active },
                          role.is_active
                            ? `Deactivated the role "${role.name}": those who hold it keep it, and nobody new is given it.`
                            : `Reactivated the role "${role.name}".`
                        )
                      }
                    />
                    <Button
                      variant="danger-outline"
                      size="sm"
                      stretch="auto"
                      label="Delete"
                      aria-label={`Delete the role ${role.name}`}
                      onClick={() => void run("delete", `roles/${role.id}/`, {}, `Deleted the role "${role.name}".`)}
                    />
                  </RowActions>
                </td>
              )}
            </tr>
          ))}
        </StructureTable>
      )}
      <RoleDialog workspaceSlug={workspaceSlug} structure={structure} role={editing} onClose={() => setEditing(null)} />
    </section>
  );
});

type TRoleForm = {
  name: string;
  description: string;
  active: boolean;
  department: string | null;
  level: string | null;
  reportsTo: string;
  acting: string;
  lead: boolean;
};

/** Add a role ("new") or edit one. Only roles on a higher level are offered to report to. */
function RoleDialog({
  workspaceSlug,
  structure,
  role,
  onClose,
}: {
  workspaceSlug: string;
  structure: TTeamosStructure;
  role: TTeamosRole | "new" | null;
  onClose: () => void;
}) {
  const { change } = useTeamosStructure();
  const existing = role && role !== "new" ? role : null;
  const blank: TRoleForm = {
    name: "",
    description: "",
    active: true,
    department: null,
    level: null,
    reportsTo: NONE,
    acting: NONE,
    lead: false,
  };
  const [form, setForm] = useState<TRoleForm>(blank);
  useEffect(() => {
    if (!role) return;
    setForm(
      existing
        ? {
            name: existing.name,
            description: existing.description,
            active: existing.is_active,
            department: existing.department_id,
            level: existing.level_id,
            reportsTo: existing.reports_to_role_id ?? NONE,
            acting: existing.acting_person?.id ?? NONE,
            lead: existing.is_lead,
          }
        : { ...blank, level: structure.levels.at(-1)?.id ?? null }
    );
    // The form is filled again each time the dialog opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [role]);

  const rank = (levelId: string | null) => structure.levels.find((level) => level.id === levelId)?.rank ?? 0;
  const levelName = (levelId: string) => structure.levels.find((level) => level.id === levelId)?.name ?? "";
  const words = levelWords(structure.terms);
  const departmentName = (id: string) => structure.departments.find((d) => d.id === id)?.name ?? "";
  const above = structure.roles.filter((r) => rank(r.level_id) < rank(form.level) && r.id !== existing?.id);
  const set = (part: Partial<TRoleForm>) => setForm((now) => ({ ...now, ...part }));
  const leadsNow = !!existing && existing.is_lead && existing.department_id === form.department;

  const save = async () => {
    const name = form.name.trim();
    if (!name) throw new Error("Type a name for the role.");
    if (!form.department) throw new Error("Choose the role's department.");
    if (!form.level) throw new Error("Choose the role's level.");
    const reportsTo = form.reportsTo === NONE ? null : form.reportsTo;
    const acting = form.acting === NONE ? null : form.acting;
    const makeLead = form.lead && !leadsNow;
    const description = form.description.trim();
    if (!existing) {
      await change(workspaceSlug, "post", "roles/", {
        name,
        description,
        department_id: form.department,
        level_id: form.level,
        reports_to_role_id: reportsTo,
        acting_person_id: acting,
        ...(makeLead ? { make_lead: true } : {}),
      });
      return;
    }
    const body: Record<string, unknown> = {};
    if (name !== existing.name) body.name = name;
    if (description !== existing.description) body.description = description;
    if (form.active !== existing.is_active) body.is_active = form.active;
    if (form.department !== existing.department_id) body.department_id = form.department;
    if (form.level !== existing.level_id) body.level_id = form.level;
    if (reportsTo !== existing.reports_to_role_id) body.reports_to_role_id = reportsTo;
    if (acting !== (existing.acting_person?.id ?? null)) body.acting_person_id = acting;
    if (makeLead) body.make_lead = true;
    await change(workspaceSlug, "patch", `roles/${existing.id}/`, body);
  };

  return (
    <StructureDialog
      open={role !== null}
      title={existing ? `Edit the role "${existing.name}"` : "Add a role"}
      submitLabel={existing ? "Save the role" : "Add the role"}
      onClose={onClose}
      onSubmit={save}
    >
      <InputField
        size="lg"
        orientation="vertical"
        name="name"
        label="Role (job title)"
        required
        value={form.name}
        onChange={(event) => set({ name: event.target.value })}
      />
      <InputField
        size="lg"
        orientation="vertical"
        name="description"
        label="Short description"
        description="What the job is, in a line. Optional."
        value={form.description}
        onChange={(event) => set({ description: event.target.value })}
      />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <SelectField<string>
          label="Department"
          size="md"
          placeholder="Choose a department"
          value={form.department}
          onValueChange={(value) => set({ department: value })}
          options={structure.departments.map((d) => ({ value: d.id, label: d.name }))}
        />
        <SelectField<string>
          label={words.Level}
          size="md"
          placeholder={`Choose ${words.a}`}
          value={form.level}
          onValueChange={(value) => set({ level: value, reportsTo: NONE })}
          options={structure.levels.map((level) => ({ value: level.id, label: level.name }))}
        />
        <SelectField<string>
          label="Reports to"
          hint={`Only roles on a higher ${words.level}.`}
          size="md"
          value={above.some((r) => r.id === form.reportsTo) ? form.reportsTo : NONE}
          onValueChange={(value) => set({ reportsTo: value ?? NONE })}
          options={[
            { value: NONE, label: "No one (the top of the chart)" },
            ...above.map((r) => ({
              value: r.id,
              label: `${r.name} · ${departmentName(r.department_id)} · ${levelName(r.level_id)}`,
            })),
          ]}
        />
        <SelectField<string>
          label="Acting holder"
          hint="Stands in while nobody holds the role."
          size="md"
          value={form.acting}
          onValueChange={(value) => set({ acting: value ?? NONE })}
          options={[
            { value: NONE, label: "No acting holder" },
            ...structure.people.map((person) => ({ value: person.id, label: person.full_name })),
          ]}
        />
      </div>
      <CheckboxField
        size="md"
        label="Lead role of its department"
        description="A department's first role leads it. To take the lead away, choose another lead role on the Departments tab."
        checked={form.lead}
        disabled={leadsNow}
        onCheckedChange={(checked) => set({ lead: checked })}
      />
      {existing && (
        <CheckboxField
          size="md"
          label="Active"
          description="An inactive role is kept by those who hold it, and cannot be given to anyone new."
          checked={form.active}
          onCheckedChange={(checked) => set({ active: checked })}
        />
      )}
    </StructureDialog>
  );
}
