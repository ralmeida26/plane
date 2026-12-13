/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { TextAreaField } from "@makeplane/propel/components/text-area-field";
import { setToast } from "@plane/blocks/toast";
import { FieldsEditor, fieldRowsOf, fieldsInput, rowId } from "@/teamos/components/fields-editor";
import type { TFieldRow } from "@/teamos/components/fields-editor";
import { RowActions, StructureDialog, StructureTable, cell, plural } from "@/teamos/components/structure/common";
import { PRIORITY_LABELS, day } from "@/teamos/components/tasks/common";
import { adminService } from "@/teamos/services/admin.service";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosTaskSchedule, TTeamosTaskType, TTeamosTaskTypeInput, TTeamosTaskTypes } from "@/teamos/types";

const NONE = "none";
const THIS = "this";
const TRIGGERS: Record<string, string> = { completed: "is done", cancelled: "is cancelled" };
const FREQUENCIES: Record<string, [string, string, string]> = {
  daily: ["Daily", "day", "days"],
  weekly: ["Weekly", "week", "weeks"],
  monthly: ["Monthly", "month", "months"],
  yearly: ["Yearly", "year", "years"],
};
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** A schedule as the line in the list says it. */
export function scheduleText(schedule: TTeamosTaskSchedule): string {
  const [, unit, units] = FREQUENCIES[schedule.frequency];
  let text = schedule.interval === 1 ? `Every ${unit}` : `Every ${schedule.interval} ${units}`;
  if (schedule.frequency === "weekly" && schedule.weekdays?.length)
    text += ` on ${schedule.weekdays.map((d) => WEEKDAYS[d]).join(", ")}`;
  if (schedule.frequency === "monthly" && schedule.month_day)
    text += schedule.month_day === -1 ? " on the last day" : ` on day ${schedule.month_day}`;
  text += `, from ${day(schedule.starts_on)}`;
  if (schedule.ends_on) text += ` to ${day(schedule.ends_on)}`;
  if (schedule.department) text += ` (${schedule.department})`;
  return schedule.paused ? `${text}, paused` : text;
}

// ---- the editor's form -----------------------------------------------------------------------------------
type TTransitionRow = { uid: string; toTypeId: string; trigger: string; whenOptionId: string };
type TScheduleRow = {
  uid: string;
  id: string | null;
  frequency: string;
  interval: string;
  weekdays: number[];
  monthDay: string;
  title: string;
  departmentId: string;
  startsOn: string;
  endsOn: string;
  paused: boolean;
};
type TForm = {
  name: string;
  description: string;
  departmentId: string;
  priority: string;
  turnaround: string;
  fields: TFieldRow[];
  transitions: TTransitionRow[];
  schedules: TScheduleRow[];
};

const BLANK: TForm = {
  name: "",
  description: "",
  departmentId: NONE,
  priority: "medium",
  turnaround: "",
  fields: [],
  transitions: [],
  schedules: [],
};

const today = () => new Date().toISOString().slice(0, 10);

function formOf(type: TTeamosTaskType): TForm {
  return {
    name: type.name,
    description: type.description ?? "",
    departmentId: type.default_department_id ?? NONE,
    priority: type.default_priority,
    turnaround: type.turnaround_days === null ? "" : String(type.turnaround_days),
    fields: fieldRowsOf(type.fields),
    transitions: type.transitions.map((t) => ({
      uid: rowId(),
      toTypeId: t.to_type_id === type.id ? THIS : t.to_type_id,
      trigger: t.trigger,
      whenOptionId: t.when_option_id ?? NONE,
    })),
    schedules: type.schedules.map((s) => ({
      uid: rowId(),
      id: s.id,
      frequency: s.frequency,
      interval: String(s.interval),
      weekdays: s.weekdays ?? [],
      monthDay: s.month_day === null ? "" : String(s.month_day),
      title: s.title ?? "",
      departmentId: s.department_id ?? NONE,
      startsOn: s.starts_on,
      endsOn: s.ends_on ?? "",
      paused: s.paused,
    })),
  };
}

/** A number as typed, or the text itself, so the server says what is wrong with it. */
const numberOf = (text: string) => (/^-?\d+$/.test(text.trim()) ? Number(text.trim()) : text.trim());

function inputOf(form: TForm, current: TTeamosTaskType | null): TTeamosTaskTypeInput {
  return {
    name: form.name,
    description: form.description.trim() || null,
    default_department_id: form.departmentId === NONE ? null : form.departmentId,
    default_priority: form.priority,
    turnaround_days: form.turnaround.trim() === "" ? null : numberOf(form.turnaround),
    fields: fieldsInput(form.fields),
    transitions: form.transitions.map((row) => ({
      to_type_id: row.toTypeId === THIS ? (current?.id ?? "") : row.toTypeId,
      trigger: row.trigger,
      when_option_id: row.whenOptionId === NONE ? null : row.whenOptionId,
    })),
    schedules: form.schedules.map((row) => ({
      id: row.id ?? undefined,
      frequency: row.frequency,
      interval: numberOf(row.interval || "1"),
      weekdays: row.frequency === "weekly" ? row.weekdays : null,
      month_day: row.frequency === "monthly" ? numberOf(row.monthDay) : null,
      title: row.title.trim() || null,
      department_id: row.departmentId === NONE ? null : row.departmentId,
      starts_on: row.startsOn || null,
      ends_on: row.endsOn || null,
      paused: row.paused,
    })),
  };
}

function TaskTypeDialog({
  data,
  type,
  onClose,
  save,
}: {
  data: TTeamosTaskTypes;
  type: TTeamosTaskType | "new" | null;
  onClose: () => void;
  save: (input: TTeamosTaskTypeInput) => Promise<void>;
}) {
  const [form, setForm] = useState<TForm>(BLANK);
  const [openedFor, setOpenedFor] = useState<TTeamosTaskType | "new" | null>(null);
  if (type !== openedFor) {
    setOpenedFor(type);
    setForm(type && type !== "new" ? formOf(type) : BLANK);
  }
  const current = type && type !== "new" ? type : null;
  const set = (change: Partial<TForm>) => setForm((now) => ({ ...now, ...change }));
  const setTransition = (index: number, change: Partial<TTransitionRow>) =>
    set({ transitions: form.transitions.map((row, i) => (i === index ? { ...row, ...change } : row)) });
  const setSchedule = (index: number, change: Partial<TScheduleRow>) =>
    set({ schedules: form.schedules.map((row, i) => (i === index ? { ...row, ...change } : row)) });
  const { departments } = data.options;
  const departmentOptions = [
    { value: NONE, label: "No default department" },
    ...departments.map((d) => ({ value: d.id, label: d.name })),
  ];
  const others = data.types.filter((t) => t.id !== current?.id);
  // The answers a follow-up may wait for: the options of this type's saved choice fields.
  const answers = form.fields
    .filter((row) => row.fieldId && row.type === "choice")
    .flatMap((row) => {
      const field = data.options.fields.find((f) => f.id === row.fieldId);
      return (field?.options ?? []).map((o) => ({ value: o.id, label: `${field?.label}: ${o.label}` }));
    });

  return (
    <StructureDialog
      open={type !== null}
      title={current ? `Edit the task type "${current.name}"` : "Add a task type"}
      submitLabel={current ? "Save changes" : "Add the task type"}
      onClose={onClose}
      onSubmit={() => save(inputOf(form, current))}
    >
      <InputField
        size="lg"
        orientation="vertical"
        name="name"
        label="Name"
        placeholder="Inspection"
        value={form.name}
        onChange={(event) => set({ name: event.target.value })}
      />
      <TextAreaField
        size="lg"
        label="What it is for"
        name="description"
        rows={2}
        value={form.description}
        onChange={(event) => set({ description: event.target.value })}
      />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <SelectField<string>
          label="Default department"
          width="fit"
          size="md"
          value={form.departmentId}
          onValueChange={(value) => set({ departmentId: value ?? NONE })}
          options={departmentOptions}
        />
        <SelectField<string>
          label="Default priority"
          width="fit"
          size="md"
          value={form.priority}
          onValueChange={(value) => set({ priority: value ?? "medium" })}
          options={data.options.priorities.map((p) => ({ value: p, label: PRIORITY_LABELS[p] ?? p }))}
        />
        <InputField
          size="md"
          orientation="vertical"
          name="turnaround"
          type="number"
          label="Turnaround (working days)"
          placeholder="No deadline"
          value={form.turnaround}
          onChange={(event) => set({ turnaround: event.target.value })}
        />
      </div>
      <p className="-mt-2 text-body-xs-regular text-tertiary">
        A task the rules make (a follow-up, a scheduled task, an intake) goes to the default department: to its queue.
        The turnaround sets the deadline, Monday to Friday: 0 is the same day; empty, no deadline.
      </p>

      <FieldsEditor
        legend="Fields a task of this type asks for"
        empty="No fields: a task of this type has a name and a description."
        note="A field belongs to the workspace: a task type or template that names a field with the same name uses the same one, with its options."
        value={form.fields}
        onChange={(fields) => set({ fields })}
        workspaceFields={data.options.fields}
        fieldTypes={data.options.field_types}
      />

      <fieldset className="flex flex-col gap-3">
        <legend className="text-body-sm-medium text-primary">What follows</legend>
        {form.transitions.length === 0 && (
          <p className="text-body-sm-regular text-tertiary">Nothing: the chain ends with this type.</p>
        )}
        {form.transitions.map((row, index) => (
          <div key={row.uid} className="flex flex-wrap items-end gap-2">
            <div className="w-28">
              <SelectField<string>
                label="When it"
                width="fit"
                size="md"
                value={row.trigger}
                onValueChange={(value) => setTransition(index, { trigger: value ?? "completed" })}
                options={data.options.triggers.map((t) => ({ value: t, label: TRIGGERS[t] ?? t }))}
              />
            </div>
            <div className="min-w-44 flex-1">
              <SelectField<string>
                label="Make a task of"
                size="md"
                placeholder="Choose a task type"
                value={row.toTypeId || null}
                onValueChange={(value) => setTransition(index, { toTypeId: value ?? "" })}
                options={[
                  ...(current ? [{ value: THIS, label: `${current.name} (this type, again)` }] : []),
                  ...others.map((t) => ({ value: t.id, label: t.name })),
                ]}
              />
            </div>
            <div className="min-w-44 flex-1">
              <SelectField<string>
                label="Only for the answer"
                size="md"
                value={row.whenOptionId}
                onValueChange={(value) => setTransition(index, { whenOptionId: value ?? NONE })}
                options={[{ value: NONE, label: "Any answer" }, ...answers]}
              />
            </div>
            <RowActions>
              <Button
                variant="ghost"
                size="sm"
                stretch="auto"
                label="Remove"
                aria-label={`Remove what follows ${index + 1}`}
                onClick={() => set({ transitions: form.transitions.filter((_, i) => i !== index) })}
              />
            </RowActions>
          </div>
        ))}
        <div>
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label="Add what follows"
            onClick={() =>
              set({
                transitions: [
                  ...form.transitions,
                  { uid: rowId(), toTypeId: "", trigger: "completed", whenOptionId: NONE },
                ],
              })
            }
          />
        </div>
        <p className="text-body-xs-regular text-tertiary">
          When a task of this type is done (or cancelled), a task of each type that follows is made, in that type&apos;s
          default department. An answer of a choice field picks the branch; a new field&apos;s answers can be chosen
          once the type is saved.
        </p>
      </fieldset>

      <fieldset className="flex flex-col gap-3">
        <legend className="text-body-sm-medium text-primary">Schedules</legend>
        {form.schedules.length === 0 && (
          <p className="text-body-sm-regular text-tertiary">None: tasks of this type are made by people.</p>
        )}
        {form.schedules.map((row, index) => {
          const [, unit, units] = FREQUENCIES[row.frequency] ?? FREQUENCIES.daily;
          return (
            <div
              key={row.uid}
              aria-label={`Schedule ${index + 1}`}
              role="group"
              className="flex flex-col gap-2 rounded-md border border-subtle p-3"
            >
              <div className="flex flex-wrap items-end gap-2">
                <div className="w-32">
                  <SelectField<string>
                    label="Repeats"
                    width="fit"
                    size="md"
                    value={row.frequency}
                    onValueChange={(value) => setSchedule(index, { frequency: value ?? "daily" })}
                    options={data.options.frequencies.map((f) => ({ value: f, label: FREQUENCIES[f]?.[0] ?? f }))}
                  />
                </div>
                <div className="w-28">
                  <InputField
                    size="md"
                    orientation="vertical"
                    name={`interval-${index}`}
                    type="number"
                    label={`Every … ${row.interval === "1" ? unit : units}`}
                    value={row.interval}
                    onChange={(event) => setSchedule(index, { interval: event.target.value })}
                  />
                </div>
                {row.frequency === "monthly" && (
                  <div className="w-36">
                    <InputField
                      size="md"
                      orientation="vertical"
                      name={`month-day-${index}`}
                      type="number"
                      label="Day of the month"
                      placeholder="-1: the last"
                      value={row.monthDay}
                      onChange={(event) => setSchedule(index, { monthDay: event.target.value })}
                    />
                  </div>
                )}
                <div className="w-40">
                  <InputField
                    size="md"
                    orientation="vertical"
                    name={`starts-${index}`}
                    type="date"
                    label="Starts on"
                    value={row.startsOn}
                    onChange={(event) => setSchedule(index, { startsOn: event.target.value })}
                  />
                </div>
                <div className="w-40">
                  <InputField
                    size="md"
                    orientation="vertical"
                    name={`ends-${index}`}
                    type="date"
                    label="Ends on"
                    value={row.endsOn}
                    onChange={(event) => setSchedule(index, { endsOn: event.target.value })}
                  />
                </div>
              </div>
              {row.frequency === "weekly" && (
                <div role="group" aria-label="On" className="flex flex-wrap gap-3">
                  {WEEKDAYS.map((name, d) => (
                    <CheckboxField
                      key={name}
                      size="md"
                      label={name}
                      checked={row.weekdays.includes(d)}
                      onCheckedChange={(checked) =>
                        setSchedule(index, {
                          weekdays: checked ? [...row.weekdays, d] : row.weekdays.filter((x) => x !== d),
                        })
                      }
                    />
                  ))}
                </div>
              )}
              <div className="flex flex-wrap items-end gap-2">
                <div className="min-w-48 flex-1">
                  <InputField
                    size="md"
                    orientation="vertical"
                    name={`title-${index}`}
                    label="Title of its tasks"
                    placeholder={`${form.name || "The type's name"} for the day`}
                    value={row.title}
                    onChange={(event) => setSchedule(index, { title: event.target.value })}
                  />
                </div>
                <div className="w-52">
                  <SelectField<string>
                    label="Department"
                    width="fit"
                    size="md"
                    value={row.departmentId}
                    onValueChange={(value) => setSchedule(index, { departmentId: value ?? NONE })}
                    options={[
                      { value: NONE, label: "The type's default" },
                      ...departments.map((d) => ({ value: d.id, label: d.name })),
                    ]}
                  />
                </div>
                <CheckboxField
                  size="md"
                  label="Paused"
                  checked={row.paused}
                  onCheckedChange={(checked) => setSchedule(index, { paused: checked })}
                />
                <RowActions>
                  <Button
                    variant="ghost"
                    size="sm"
                    stretch="auto"
                    label="Remove"
                    aria-label={`Remove schedule ${index + 1}`}
                    onClick={() => set({ schedules: form.schedules.filter((_, i) => i !== index) })}
                  />
                </RowActions>
              </div>
            </div>
          );
        })}
        <div>
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label="Add a schedule"
            onClick={() =>
              set({
                schedules: [
                  ...form.schedules,
                  {
                    uid: rowId(),
                    id: null,
                    frequency: "weekly",
                    interval: "1",
                    weekdays: [0],
                    monthDay: "1",
                    title: "",
                    departmentId: NONE,
                    startsOn: today(),
                    endsOn: "",
                    paused: false,
                  },
                ],
              })
            }
          />
        </div>
        <p className="text-body-xs-regular text-tertiary">
          On each day a schedule falls on, the rules make one task of this type in its department&apos;s queue. A day of
          the month a month does not have is that month&apos;s last day.
        </p>
      </fieldset>
    </StructureDialog>
  );
}

/**
 * Admin › Task types: the company's task types (task_types.py), each with its defaults, fields, what follows it
 * and its schedules; added, changed and retired by whoever may manage the company set-up. Rebuilt from test-plane's
 * "Task types" tab (static/admin.html).
 */
export function AdminTaskTypes({ workspaceSlug }: { workspaceSlug: string }) {
  const read = useSWR(["TEAMOS_TASK_TYPES", workspaceSlug], () => adminService.taskTypes(workspaceSlug), {
    revalidateOnFocus: false,
  });
  const [editing, setEditing] = useState<TTeamosTaskType | "new" | null>(null);
  const [retiring, setRetiring] = useState<TTeamosTaskType | null>(null);

  if (read.error)
    return (
      <p role="alert" className="text-body-sm-regular text-danger-primary">
        The task types could not be read: {toTeamosError(read.error).message}
      </p>
    );
  const data = read.data;
  if (!data) return <p className="text-body-sm-regular text-tertiary">Reading the task types…</p>;

  const save = async (input: TTeamosTaskTypeInput) => {
    if (editing && editing !== "new") await adminService.changeTaskType(workspaceSlug, editing.id, input);
    else await adminService.addTaskType(workspaceSlug, input);
    setToast({ type: "success", title: editing && editing !== "new" ? "Saved the task type" : "Added the task type" });
    await read.mutate();
  };

  return (
    <section aria-labelledby="admin-task-types" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex max-w-3xl flex-col gap-1">
          <h2 id="admin-task-types" className="text-body-md-medium text-primary">
            Task types
          </h2>
          <p className="text-body-sm-regular text-secondary">
            A task type says what a task asks for and where it goes: its default department and priority, its
            turnaround, its fields, the tasks that follow it, and its schedules. Each type is a label of the Tasks
            project in Plane.
          </p>
        </div>
        {data.can_edit && (
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label="Add a task type"
            onClick={() => setEditing("new")}
          />
        )}
      </div>
      <StructureTable
        head={["Name", "Default department", "Priority", "Turnaround", "What follows", "Schedules", "Tasks", ""]}
        empty="No task types yet."
      >
        {data.types.map((type) => (
          <tr key={type.id} aria-label={type.name}>
            <td className={cell}>
              <div className="flex flex-col">
                <span className="text-body-sm-medium">{type.name}</span>
                {type.description && <span className="text-body-xs-regular text-tertiary">{type.description}</span>}
                {type.fields.length > 0 && (
                  <span className="text-body-xs-regular text-tertiary">
                    Asks for {type.fields.map((f) => f.label).join(", ")}
                  </span>
                )}
              </div>
            </td>
            <td className={cell}>{type.default_department ?? "None"}</td>
            <td className={cell}>{PRIORITY_LABELS[type.default_priority] ?? type.default_priority}</td>
            <td className={`${cell} whitespace-nowrap`}>
              {type.turnaround_days === null ? "No deadline" : plural(type.turnaround_days, "working day")}
            </td>
            <td className={cell}>
              {type.transitions.length === 0
                ? "—"
                : type.transitions
                    .map(
                      (t) =>
                        `${t.to_type}${t.when ? ` (${t.when})` : ""}${t.trigger === "cancelled" ? " if cancelled" : ""}`
                    )
                    .join("; ")}
            </td>
            <td className={cell}>
              {type.schedules.length === 0 ? "—" : type.schedules.map((s) => scheduleText(s)).join("; ")}
            </td>
            <td className={cell}>{type.task_count}</td>
            <td className={cell}>
              {data.can_edit && (
                <RowActions>
                  <Button
                    variant="ghost"
                    size="sm"
                    stretch="auto"
                    label="Edit"
                    aria-label={`Edit ${type.name}`}
                    onClick={() => setEditing(type)}
                  />
                  <Button
                    variant="ghost"
                    size="sm"
                    stretch="auto"
                    label="Retire"
                    aria-label={`Retire ${type.name}`}
                    onClick={() => setRetiring(type)}
                  />
                </RowActions>
              )}
            </td>
          </tr>
        ))}
      </StructureTable>
      <TaskTypeDialog data={data} type={editing} onClose={() => setEditing(null)} save={save} />
      <StructureDialog
        open={retiring !== null}
        title={retiring ? `Retire "${retiring.name}"?` : ""}
        submitLabel="Retire the task type"
        danger
        onClose={() => setRetiring(null)}
        onSubmit={async () => {
          if (!retiring) return;
          const answer = await adminService.retireTaskType(workspaceSlug, retiring.id);
          setToast({ type: "success", title: "Retired the task type", message: answer.message });
          await read.mutate();
        }}
      >
        <p className="text-body-sm-regular text-secondary">
          Its {retiring ? plural(retiring.task_count, "task") : "tasks"} keep the type; no new task can be of it, and
          the types that it follows no longer lead to it.
        </p>
      </StructureDialog>
    </section>
  );
}
