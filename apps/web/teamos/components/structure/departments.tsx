/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { useTeamosStructure } from "@/teamos/hooks/use-teamos";
import type { TTeamosDepartment, TTeamosStructure } from "@/teamos/types";
import { NameDialog, RowActions, StructureDialog, StructureTable, cell, useStructureChange } from "./common";

const NO_LEAD = "none";

type TDialog = { kind: "add" } | { kind: "rename" | "merge" | "split"; department: TTeamosDepartment } | null;

/**
 * Structure › Departments. A department sits under the department of the role its lead role reports to;
 * its path follows from that.
 */
export const StructureDepartments = observer(function StructureDepartments({
  workspaceSlug,
  structure,
}: {
  workspaceSlug: string;
  structure: TTeamosStructure;
}) {
  const { change } = useTeamosStructure();
  const run = useStructureChange(workspaceSlug);
  const [dialog, setDialog] = useState<TDialog>(null);
  const { departments, roles, can_edit: canEdit } = structure;
  const rolesOf = (department: TTeamosDepartment) => roles.filter((role) => role.department_id === department.id);
  const roleName = (id: string | null) => roles.find((role) => role.id === id)?.name ?? "No lead role";

  return (
    <section aria-labelledby="structure-departments" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-col gap-1">
          <h2 id="structure-departments" className="text-body-md-medium text-primary">
            Departments
          </h2>
          <p className="text-body-sm-regular text-secondary">
            A department sits under the department of the role its lead role reports to.
          </p>
        </div>
        {canEdit && (
          <Button
            variant="primary"
            size="sm"
            stretch="auto"
            label="Add a department"
            onClick={() => setDialog({ kind: "add" })}
          />
        )}
      </div>
      <StructureTable
        head={["Department", "Path", "Lead role", "Led by", "Roles", "People", ...(canEdit ? [""] : [])]}
        empty="No departments yet."
      >
        {departments.map((department) => (
          <tr key={department.id}>
            <td className={cell}>{department.name}</td>
            <td className={`${cell} text-secondary`}>{department.path.join(" › ")}</td>
            <td className={cell}>
              {canEdit && rolesOf(department).length > 0 ? (
                <SelectField<string>
                  aria-label={`Lead role of ${department.name}`}
                  size="md"
                  width="fit"
                  value={department.lead_role_id ?? NO_LEAD}
                  onValueChange={(value) => {
                    if (value === null || value === (department.lead_role_id ?? NO_LEAD)) return;
                    const lead = value === NO_LEAD ? null : value;
                    void run(
                      "patch",
                      `departments/${department.id}/`,
                      { lead_role_id: lead },
                      lead
                        ? `"${roleName(lead)}" now leads ${department.name}.`
                        : `${department.name} has no lead role now.`
                    );
                  }}
                  options={[
                    { value: NO_LEAD, label: "No lead role" },
                    ...rolesOf(department).map((role) => ({ value: role.id, label: role.name })),
                  ]}
                />
              ) : (
                roleName(department.lead_role_id)
              )}
            </td>
            <td className={cell}>{department.lead_person?.full_name ?? "—"}</td>
            <td className={cell}>{department.role_count}</td>
            <td className={cell}>{department.member_count}</td>
            {canEdit && (
              <td className={cell}>
                <RowActions>
                  <Button
                    variant="secondary"
                    size="sm"
                    stretch="auto"
                    label="Rename"
                    aria-label={`Rename the department ${department.name}`}
                    onClick={() => setDialog({ kind: "rename", department })}
                  />
                  <Button
                    variant="secondary"
                    size="sm"
                    stretch="auto"
                    label="Merge into…"
                    aria-label={`Merge the department ${department.name} into another`}
                    disabled={departments.length < 2}
                    onClick={() => setDialog({ kind: "merge", department })}
                  />
                  <Button
                    variant="secondary"
                    size="sm"
                    stretch="auto"
                    label="Split…"
                    aria-label={`Split roles out of the department ${department.name}`}
                    disabled={department.role_count === 0}
                    onClick={() => setDialog({ kind: "split", department })}
                  />
                  <Button
                    variant="danger-outline"
                    size="sm"
                    stretch="auto"
                    label="Retire"
                    aria-label={`Retire the department ${department.name}`}
                    onClick={() =>
                      void run(
                        "delete",
                        `departments/${department.id}/`,
                        {},
                        `Retired the department "${department.name}".`
                      )
                    }
                  />
                </RowActions>
              </td>
            )}
          </tr>
        ))}
      </StructureTable>

      <NameDialog
        open={dialog?.kind === "add"}
        title="Add a department"
        label="Department name"
        submitLabel="Add the department"
        onClose={() => setDialog(null)}
        save={(name) => change(workspaceSlug, "post", "departments/", { name })}
      />
      <NameDialog
        open={dialog?.kind === "rename"}
        title={dialog?.kind === "rename" ? `Rename the department "${dialog.department.name}"` : ""}
        label="Department name"
        initial={dialog?.kind === "rename" ? dialog.department.name : ""}
        onClose={() => setDialog(null)}
        save={(name) =>
          dialog?.kind === "rename"
            ? change(workspaceSlug, "patch", `departments/${dialog.department.id}/`, { name })
            : Promise.resolve()
        }
      />
      <MergeDialog
        workspaceSlug={workspaceSlug}
        structure={structure}
        department={dialog?.kind === "merge" ? dialog.department : null}
        onClose={() => setDialog(null)}
      />
      <SplitDialog
        workspaceSlug={workspaceSlug}
        structure={structure}
        department={dialog?.kind === "split" ? dialog.department : null}
        onClose={() => setDialog(null)}
      />
    </section>
  );
});

type TDepartmentDialogProps = {
  workspaceSlug: string;
  structure: TTeamosStructure;
  department: TTeamosDepartment | null;
  onClose: () => void;
};

/** Merge a department into another: its roles, and the people in them, move there; it is retired. */
function MergeDialog({ workspaceSlug, structure, department, onClose }: TDepartmentDialogProps) {
  const { change } = useTeamosStructure();
  const others = structure.departments.filter((d) => d.id !== department?.id);
  const [into, setInto] = useState<string | null>(null);
  useEffect(() => {
    if (department) setInto(null);
  }, [department]);
  return (
    <StructureDialog
      open={department !== null}
      title={department ? `Merge "${department.name}" into another department` : ""}
      submitLabel="Merge"
      danger
      onClose={onClose}
      onSubmit={async () => {
        if (!department) return;
        if (!into) throw new Error("Choose the department to merge into.");
        await change(workspaceSlug, "post", `departments/${department.id}/merge/`, { into_department_id: into });
      }}
    >
      <p className="text-body-sm-regular text-secondary">
        The roles of {department?.name}, and the people in them, move to the department you choose. {department?.name}{" "}
        is then retired.
      </p>
      <SelectField<string>
        label="Merge into"
        size="md"
        value={into}
        placeholder="Choose a department"
        onValueChange={setInto}
        options={others.map((d) => ({ value: d.id, label: d.name }))}
      />
    </StructureDialog>
  );
}

/** Split roles out of a department into a new one. */
function SplitDialog({ workspaceSlug, structure, department, onClose }: TDepartmentDialogProps) {
  const { change } = useTeamosStructure();
  const roles = structure.roles.filter((role) => role.department_id === department?.id);
  const [name, setName] = useState("");
  const [moving, setMoving] = useState<string[]>([]);
  const [lead, setLead] = useState<string>(NO_LEAD);
  useEffect(() => {
    if (department) {
      setName("");
      setMoving([]);
      setLead(NO_LEAD);
    }
  }, [department]);
  const levelName = (id: string) => structure.levels.find((level) => level.id === id)?.name ?? "";
  return (
    <StructureDialog
      open={department !== null}
      title={department ? `Split roles out of "${department.name}"` : ""}
      submitLabel="Split"
      onClose={onClose}
      onSubmit={async () => {
        if (!department) return;
        if (!name.trim()) throw new Error("Type a name for the new department.");
        await change(workspaceSlug, "post", `departments/${department.id}/split/`, {
          name: name.trim(),
          role_ids: moving,
          lead_role_id: lead === NO_LEAD ? null : lead,
        });
      }}
    >
      <InputField
        size="lg"
        orientation="vertical"
        name="name"
        label="New department name"
        required
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-body-sm-medium text-primary">Roles that move into it</legend>
        {roles.map((role) => (
          <CheckboxField
            key={role.id}
            size="md"
            label={`${role.name} · ${levelName(role.level_id)}`}
            checked={moving.includes(role.id)}
            onCheckedChange={(checked) => {
              setMoving((now) => (checked ? [...now, role.id] : now.filter((id) => id !== role.id)));
              if (!checked && lead === role.id) setLead(NO_LEAD);
            }}
          />
        ))}
      </fieldset>
      <SelectField<string>
        label="Lead role of the new department"
        hint="One of the roles that move."
        size="md"
        value={lead}
        onValueChange={(value) => setLead(value ?? NO_LEAD)}
        options={[
          { value: NO_LEAD, label: "No lead role" },
          ...roles.filter((role) => moving.includes(role.id)).map((role) => ({ value: role.id, label: role.name })),
        ]}
      />
    </StructureDialog>
  );
}
