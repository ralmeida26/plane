/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { renderFormattedDate } from "@plane/utils";
import { TeamosTasksService } from "@/teamos/services/tasks.service";
import type { TTeamosTaskPerson, TTeamosTaskView, TTeamosTasksMeta, TTeamosTemplateField } from "@/teamos/types";
import { inputType } from "@/teamos/components/field-input";

export const tasksService = new TeamosTasksService();

/** The tabs of the Tasks page, as test-plane named them; "Records" is every record (parent) the person sees. */
export const TABS: { id: string; label: string; view: TTeamosTaskView; parents?: "only" }[] = [
  { id: "mine", label: "My work", view: "mine" },
  { id: "team", label: "Department queue", view: "team" },
  { id: "created", label: "Created by me", view: "created" },
  { id: "waiting", label: "Waiting on others", view: "waiting" },
  { id: "all", label: "Everything I can see", view: "all" },
  { id: "records", label: "Records", view: "all", parents: "only" },
];

/** Plane's state groups, as its own pages name them. */
export const GROUP_LABELS: Record<string, string> = {
  backlog: "Backlog",
  unstarted: "Todo",
  started: "In progress",
  completed: "Done",
  cancelled: "Cancelled",
};

export const PRIORITY_LABELS: Record<string, string> = {
  urgent: "Urgent",
  high: "High",
  medium: "Medium",
  low: "Low",
  none: "None",
};

export const NOBODY = "nobody";

export const day = (date: string | null | undefined) => (date ? (renderFormattedDate(date) ?? date) : "—");

export const plural = (count: number, one: string, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;

/** Whom the signed-in person may make the owner of a task: themself, and the people of the departments their
 * role assigns to. The server checks again. */
export function ownerChoices(meta: TTeamosTasksMeta, reassign = false): TTeamosTaskPerson[] {
  const { me } = meta;
  const may = me.is_admin || (reassign ? me.can_reassign : me.can_assign);
  return meta.people.filter(
    (p) =>
      p.user_id === me.user_id ||
      (may && (me.assignable_department_ids === null || me.assignable_department_ids.includes(p.department_id)))
  );
}

/** "Hugo, Handler (3 open)": a person in an owner list, with their load against the limit. */
export const personLabel = (person: TTeamosTaskPerson, meta: TTeamosTasksMeta) =>
  `${person.user_id === meta.me.user_id ? `${person.name} (you)` : person.name}, ${person.role_name} (${person.open_tasks} of ${meta.open_limit} open)`;

/** The fields of a task type or an intake template, as a form asks for them; values by the field's key. */
export function FieldInputs({
  fields,
  values,
  onChange,
}: {
  fields: TTeamosTemplateField[];
  values: Record<string, string>;
  onChange: (key: string, value: string) => void;
}) {
  if (fields.length === 0) return null;
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {fields.map((field) => {
        const label = field.required ? `${field.label} *` : field.label;
        const value = values[field.key] ?? "";
        if (field.type === "choice")
          return (
            <SelectField<string>
              key={field.field_id}
              label={label}
              size="md"
              placeholder="Choose"
              value={value || null}
              onValueChange={(choice) => onChange(field.key, choice ?? "")}
              options={field.options.map((option) => ({ value: option.id, label: option.label }))}
            />
          );
        return (
          <InputField
            key={field.field_id}
            size="md"
            orientation="vertical"
            name={`field-${field.key}`}
            label={label}
            type={inputType(field.type)}
            value={value}
            onChange={(event) => onChange(field.key, event.target.value)}
          />
        );
      })}
    </div>
  );
}
