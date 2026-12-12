/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { Fragment, useEffect, useState } from "react";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { useTeamosStructure } from "@/teamos/hooks/use-teamos";
import type { TTeamosLevel, TTeamosRole, TTeamosSetting, TTeamosStructure } from "@/teamos/types";
import {
  ASSIGN_SCOPE_LABELS,
  SETTING_LABELS,
  SOURCE_LABELS,
  StructureDialog,
  StructureTable,
  VISIBILITY_SCOPE_LABELS,
  cell,
  levelWords,
  useStructureChange,
} from "./common";

/** The columns of the grid: the five yes-or-no permissions, then the two scopes. */
const COLUMNS: Exclude<TTeamosSetting, "assign_departments">[] = [
  "can_create_tickets",
  "can_create_projects",
  "can_assign",
  "can_reassign",
  "can_edit_chart",
  "assign_scope",
  "visibility_scope",
];
const UNSET = "unset";
const CHOICES: Record<string, Record<string, string>> = {
  assign_scope: ASSIGN_SCOPE_LABELS,
  visibility_scope: VISIBILITY_SCOPE_LABELS,
};

const choicesOf = (key: string): Record<string, string> => CHOICES[key] ?? { true: "Yes", false: "No" };

/** A value in words: "Yes", "No", or the scope's label. */
const inWords = (key: string, value: unknown) => choicesOf(key)[String(value)] ?? String(value);

type TRow = { kind: "levels"; row: TTeamosLevel } | { kind: "roles"; row: TTeamosRole };

/**
 * Structure › Permissions: what each level, and each role on it, may do. A role takes its level's
 * setting unless it sets its own; a level that sets nothing leaves it to the role map ("Automatic").
 */
export const StructurePermissions = observer(function StructurePermissions({
  workspaceSlug,
  structure,
}: {
  workspaceSlug: string;
  structure: TTeamosStructure;
}) {
  const run = useStructureChange(workspaceSlug);
  const [naming, setNaming] = useState<TRow | null>(null);
  const { levels, roles, can_edit: canEdit } = structure;
  const words = levelWords(structure.terms);
  const departmentName = (id: string) => structure.departments.find((d) => d.id === id)?.name ?? "";

  const setting = (item: TRow, key: (typeof COLUMNS)[number]) => {
    const own = item.row.settings[key];
    const role = item.kind === "roles" ? item.row : null;
    const label = `${SETTING_LABELS[key]}: ${item.row.name}`;
    const effective = role ? (
      <span className="text-caption-sm-regular text-tertiary">
        {inWords(key, role.permissions[key])} ·{" "}
        {role.sources[key] === "level" ? words.level : SOURCE_LABELS[role.sources[key]]}
      </span>
    ) : null;
    const named =
      key === "assign_scope" && (role ? role.permissions.assign_scope : own) === "named" ? (
        <Button
          variant="ghost"
          size="xs"
          stretch="auto"
          label={`Departments… (${(role ? role.permissions : item.row.settings).assign_departments.length})`}
          aria-label={`Named departments: ${item.row.name}`}
          onClick={() => setNaming(item)}
        />
      ) : null;
    if (!canEdit) {
      return (
        <div className="flex flex-col gap-0.5">
          <span>{own === null ? (role ? `As its ${words.level}` : "Automatic") : inWords(key, own)}</span>
          {effective}
        </div>
      );
    }
    const current = own === null ? UNSET : String(own);
    return (
      <div className="flex flex-col items-start gap-0.5">
        <SelectField<string>
          aria-label={label}
          size="md"
          width="fit"
          value={current}
          onValueChange={(value) => {
            if (value === null || value === current) return;
            const choice = value === UNSET ? null : CHOICES[key] ? value : value === "true";
            void run(
              "patch",
              `${item.kind}/${item.row.id}/`,
              { [key]: choice },
              `${SETTING_LABELS[key]} of "${item.row.name}": ${
                choice === null ? (role ? `as its ${words.level}` : "automatic") : inWords(key, choice)
              }.`
            );
          }}
          options={[
            { value: UNSET, label: role ? `As its ${words.level}` : "Automatic" },
            ...Object.entries(choicesOf(key)).map(([value, text]) => ({ value, label: text })),
          ]}
        />
        {effective}
        {named}
      </div>
    );
  };

  return (
    <section aria-labelledby="structure-permissions" className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 id="structure-permissions" className="text-body-md-medium text-primary">
          Permissions
        </h2>
        <p className="max-w-3xl text-body-sm-regular text-secondary">
          Each {words.level}, and each role under it. A role takes its {words.level}&apos;s setting unless it sets its
          own. Automatic means the role map decides: whoever leads others may assign and reassign in their own
          department and sees it and the departments below; the top of the chart sees and assigns everywhere; everybody
          may create tickets and projects; editing the org chart is never automatic. Workspace admins may always do
          everything.
        </p>
      </div>
      <StructureTable
        head={[`${words.Level} / role`, ...COLUMNS.map((key) => SETTING_LABELS[key])]}
        empty={`No ${words.levels} yet.`}
      >
        {levels.map((level) => (
          <Fragment key={level.id}>
            <tr className="bg-layer-1">
              <th scope="row" className={`${cell} text-body-sm-semibold`}>
                {level.name}
              </th>
              {COLUMNS.map((key) => (
                <td key={key} className={cell}>
                  {setting({ kind: "levels", row: level }, key)}
                </td>
              ))}
            </tr>
            {roles
              .filter((role) => role.level_id === level.id)
              .map((role) => (
                <tr key={role.id}>
                  <th scope="row" className={`${cell} pl-6 text-body-sm-regular`}>
                    {role.name} <span className="text-tertiary">· {departmentName(role.department_id)}</span>
                  </th>
                  {COLUMNS.map((key) => (
                    <td key={key} className={cell}>
                      {setting({ kind: "roles", row: role }, key)}
                    </td>
                  ))}
                </tr>
              ))}
          </Fragment>
        ))}
      </StructureTable>
      <NamedDepartmentsDialog
        workspaceSlug={workspaceSlug}
        structure={structure}
        item={naming}
        onClose={() => setNaming(null)}
      />
    </section>
  );
});

/** The departments, besides its own, a level's or a role's holders may assign to with "Own and named". */
function NamedDepartmentsDialog({
  workspaceSlug,
  structure,
  item,
  onClose,
}: {
  workspaceSlug: string;
  structure: TTeamosStructure;
  item: TRow | null;
  onClose: () => void;
}) {
  const { change } = useTeamosStructure();
  const [chosen, setChosen] = useState<string[]>([]);
  useEffect(() => {
    if (item) setChosen([...item.row.settings.assign_departments]);
  }, [item]);
  return (
    <StructureDialog
      open={item !== null}
      title={item ? `Named departments: ${item.row.name}` : ""}
      submitLabel="Save"
      onClose={onClose}
      onSubmit={async () => {
        if (item) await change(workspaceSlug, "patch", `${item.kind}/${item.row.id}/`, { assign_departments: chosen });
      }}
    >
      <p className="text-body-sm-regular text-secondary">
        The departments, besides their own, whose members the holders may assign work to.
        {item?.kind === "roles" && ` Choose none to use the ${levelWords(structure.terms).level}'s list.`}
      </p>
      <div className="flex flex-col gap-2">
        {structure.departments.map((department) => (
          <CheckboxField
            key={department.id}
            size="md"
            label={department.name}
            checked={chosen.includes(department.id)}
            onCheckedChange={(checked) =>
              setChosen((now) => (checked ? [...now, department.id] : now.filter((id) => id !== department.id)))
            }
          />
        ))}
      </div>
    </StructureDialog>
  );
}
