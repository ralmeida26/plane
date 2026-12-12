/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import useSWR from "swr";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { TextAreaField } from "@makeplane/propel/components/text-area-field";
import { setToast } from "@plane/blocks/toast";
import { StructureDialog } from "@/teamos/components/structure/common";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosTaskChange, TTeamosTaskDetail, TTeamosTaskPerson, TTeamosTasksMeta } from "@/teamos/types";
import { FieldInputs, NOBODY, PRIORITY_LABELS, day, ownerChoices, personLabel, plural, tasksService } from "./common";

const NONE = "none";
const DEFAULT = "default";

/** Runs a request that may come back "over the open task limit: assign anyway?". The first refusal turns the
 * dialog's button into "… anyway" (its reason stays in the dialog); the next submit sends confirm: true. */
function useConfirm(open: boolean) {
  const [confirming, setConfirming] = useState(false);
  useEffect(() => {
    if (open) setConfirming(false);
  }, [open]);
  const run = async <T,>(call: (confirm: boolean) => Promise<T>): Promise<T> => {
    try {
      return await call(confirming);
    } catch (failure) {
      const error = toTeamosError(failure);
      if (error.needsConfirm) setConfirming(true);
      throw error;
    }
  };
  return { confirming, run };
}

type TDialogProps = { open: boolean; workspaceSlug: string; meta: TTeamosTasksMeta; onClose: () => void };

/** New task: a name, a type (with its fields), an owner or a department's queue, and its dates. */
export function NewTaskDialog({ open, workspaceSlug, meta, onClose, onDone }: TDialogProps & { onDone: () => void }) {
  const mine = meta.people.some((p) => p.user_id === meta.me.user_id);
  const blank = () => ({
    name: "",
    typeId: NONE,
    owner: mine ? meta.me.user_id : NOBODY,
    departmentId: meta.me.department_id ?? NONE,
    priority: DEFAULT,
    start: "",
    deadline: "",
    description: "",
    values: {} as Record<string, string>,
  });
  const [form, setForm] = useState(blank);
  const { confirming, run } = useConfirm(open);
  useEffect(() => {
    if (open) setForm(blank());
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a fresh form each time it opens
  }, [open]);
  const set = (change: Partial<ReturnType<typeof blank>>) => setForm((before) => ({ ...before, ...change }));
  const type = meta.types.find((t) => t.id === form.typeId);

  return (
    <StructureDialog
      open={open}
      title="New task"
      submitLabel={confirming ? "Assign anyway" : "Create task"}
      onClose={onClose}
      onSubmit={async () => {
        const answer = await run((confirm) =>
          tasksService.create(workspaceSlug, {
            name: form.name,
            description: form.description || undefined,
            type_id: type?.id ?? null,
            owner_user_id: form.owner === NOBODY ? null : form.owner,
            department_id: form.owner === NOBODY && form.departmentId !== NONE ? form.departmentId : null,
            ...(form.priority === DEFAULT ? {} : { priority: form.priority }),
            start_date: form.start || null,
            deadline: form.deadline || null,
            values: form.values,
            confirm,
          })
        );
        setToast({ type: "success", title: `Made ${answer.task.key}.`, message: answer.routed ?? undefined });
        onDone();
      }}
    >
      <InputField
        size="lg"
        orientation="vertical"
        name="name"
        label="Name"
        required
        value={form.name}
        onChange={(event) => set({ name: event.target.value })}
      />
      <SelectField<string>
        label="Type"
        size="md"
        value={form.typeId}
        hint={type?.description ?? undefined}
        onValueChange={(value) => set({ typeId: value ?? NONE, values: {} })}
        options={[{ value: NONE, label: "No type" }, ...meta.types.map((t) => ({ value: t.id, label: t.name }))]}
      />
      {type && (
        <FieldInputs
          fields={type.fields}
          values={form.values}
          onChange={(key, value) => set({ values: { ...form.values, [key]: value } })}
        />
      )}
      <SelectField<string>
        label="Owner"
        size="md"
        value={form.owner}
        hint="Someone your role may not assign to gets it through their department's queue."
        onValueChange={(value) => set({ owner: value ?? NOBODY })}
        options={[
          { value: NOBODY, label: "Nobody: it waits in a department's queue" },
          ...meta.people.map((p) => ({ value: p.user_id, label: personLabel(p, meta) })),
        ]}
      />
      {form.owner === NOBODY && (
        <SelectField<string>
          label="Department"
          size="md"
          value={form.departmentId}
          onValueChange={(value) => set({ departmentId: value ?? NONE })}
          options={[
            { value: NONE, label: type?.default_department_id ? "The type's department" : "My own department" },
            ...meta.departments.map((d) => ({ value: d.id, label: d.path || d.name })),
          ]}
        />
      )}
      <SelectField<string>
        label="Priority"
        size="md"
        value={form.priority}
        onValueChange={(value) => set({ priority: value ?? DEFAULT })}
        options={[
          { value: DEFAULT, label: type?.default_priority ? `The type's (${type.default_priority})` : "None" },
          ...meta.priorities.map((p) => ({ value: p, label: PRIORITY_LABELS[p] ?? p })),
        ]}
      />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <InputField
          size="md"
          orientation="vertical"
          name="start_date"
          label="Start date"
          type="date"
          value={form.start}
          onChange={(event) => set({ start: event.target.value })}
        />
        <InputField
          size="md"
          orientation="vertical"
          name="deadline"
          label="Deadline"
          type="date"
          description={
            type?.turnaround_days != null ? `Empty: ${plural(type.turnaround_days, "working day")}.` : undefined
          }
          value={form.deadline}
          onChange={(event) => set({ deadline: event.target.value })}
        />
      </div>
      <TextAreaField
        size="lg"
        name="description"
        label="Description"
        rows={4}
        value={form.description}
        onChange={(event) => set({ description: event.target.value })}
      />
    </StructureDialog>
  );
}

/** Fill in an intake: a template's fields open its record and its first tasks. */
export function IntakeDialog({ open, workspaceSlug, meta, onClose, onDone }: TDialogProps & { onDone: () => void }) {
  const [templateId, setTemplateId] = useState(meta.templates[0]?.id ?? "");
  const [values, setValues] = useState<Record<string, string>>({});
  useEffect(() => {
    if (open) {
      setTemplateId(meta.templates[0]?.id ?? "");
      setValues({});
    }
  }, [open, meta.templates]);
  const template = meta.templates.find((t) => t.id === templateId);

  return (
    <StructureDialog
      open={open}
      title="Fill in an intake"
      submitLabel="Submit"
      onClose={onClose}
      onSubmit={async () => {
        if (!template) throw new Error("Choose an intake template.");
        const answer = await tasksService.submitIntake(workspaceSlug, template.id, values);
        setToast({
          type: "success",
          title: `Opened ${answer.parent.key}: ${answer.parent.name}.`,
          message: answer.tasks.length ? `First tasks: ${answer.tasks.map((t) => t.key).join(", ")}.` : undefined,
        });
        onDone();
      }}
    >
      <SelectField<string>
        label="Intake template"
        size="md"
        value={templateId || null}
        hint={template?.description ?? undefined}
        onValueChange={(value) => {
          setTemplateId(value ?? "");
          setValues({});
        }}
        options={meta.templates.map((t) => ({ value: t.id, label: t.name }))}
      />
      {template && (
        <>
          <FieldInputs
            fields={template.fields}
            values={values}
            onChange={(key, value) => setValues((before) => ({ ...before, [key]: value }))}
          />
          {template.first_types.length > 0 && (
            <p className="text-body-sm-regular text-secondary">
              It opens a record and starts: {template.first_types.map((t) => t.name).join(", ")}.
            </p>
          )}
        </>
      )}
    </StructureDialog>
  );
}

type TTaskDialogProps = TDialogProps & { detail: TTeamosTaskDetail; onSaved: (detail: TTeamosTaskDetail) => void };

/** Change a task: its name, description, priority, state, dates, and its department while nobody owns it. */
export function ChangeTaskDialog({ open, workspaceSlug, meta, detail, onClose, onSaved }: TTaskDialogProps) {
  const task = detail.task;
  const initial = () => ({
    name: task.name,
    description: detail.description,
    priority: task.priority,
    stateId: task.state.id,
    start: task.start_date ?? "",
    deadline: task.deadline ?? "",
    reason: "",
    departmentId: task.department_id ?? NONE,
  });
  const [form, setForm] = useState(initial);
  useEffect(() => {
    if (open) setForm(initial());
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the task as it is when the dialog opens
  }, [open]);
  const set = (change: Partial<ReturnType<typeof initial>>) => setForm((before) => ({ ...before, ...change }));
  const movesDeadline = !!task.deadline && form.deadline !== task.deadline;

  return (
    <StructureDialog
      open={open}
      title={`Change ${task.key}`}
      submitLabel="Save"
      onClose={onClose}
      onSubmit={async () => {
        const change: TTeamosTaskChange = {};
        if (form.name !== task.name) change.name = form.name;
        if (form.description !== detail.description) change.description = form.description;
        if (form.priority !== task.priority) change.priority = form.priority;
        if (form.stateId !== task.state.id) change.state_id = form.stateId;
        if (form.start !== (task.start_date ?? "")) change.start_date = form.start || null;
        if (form.deadline !== (task.deadline ?? "")) {
          change.deadline = form.deadline || null;
          if (form.reason) change.deadline_reason = form.reason;
        }
        if (!task.owner_user_id && form.departmentId !== (task.department_id ?? NONE) && form.departmentId !== NONE)
          change.department_id = form.departmentId;
        if (Object.keys(change).length === 0) return;
        onSaved(await tasksService.change(workspaceSlug, task.id, change));
        setToast({ type: "success", title: `Saved ${task.key}.` });
      }}
    >
      <InputField
        size="lg"
        orientation="vertical"
        name="name"
        label="Name"
        required
        value={form.name}
        onChange={(event) => set({ name: event.target.value })}
      />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <SelectField<string>
          label="State"
          size="md"
          value={form.stateId}
          onValueChange={(value) => set({ stateId: value ?? task.state.id })}
          options={meta.states.map((s) => ({ value: s.id, label: s.name }))}
        />
        <SelectField<string>
          label="Priority"
          size="md"
          value={form.priority}
          onValueChange={(value) => set({ priority: value ?? task.priority })}
          options={meta.priorities.map((p) => ({ value: p, label: PRIORITY_LABELS[p] ?? p }))}
        />
        <InputField
          size="md"
          orientation="vertical"
          name="start_date"
          label="Start date"
          type="date"
          value={form.start}
          onChange={(event) => set({ start: event.target.value })}
        />
        <InputField
          size="md"
          orientation="vertical"
          name="deadline"
          label="Deadline"
          type="date"
          value={form.deadline}
          onChange={(event) => set({ deadline: event.target.value })}
        />
      </div>
      {movesDeadline && (
        <InputField
          size="md"
          orientation="vertical"
          name="deadline_reason"
          label="Why the deadline moves"
          description={`It was ${day(task.deadline)}. The reason is a comment on the task.`}
          required
          value={form.reason}
          onChange={(event) => set({ reason: event.target.value })}
        />
      )}
      {!task.owner_user_id && !task.is_parent && (
        <SelectField<string>
          label="Department"
          size="md"
          value={form.departmentId}
          hint="A task with an owner is in its owner's department."
          onValueChange={(value) => set({ departmentId: value ?? NONE })}
          options={[
            ...(task.department_id ? [] : [{ value: NONE, label: "No department yet" }]),
            ...meta.departments.map((d) => ({ value: d.id, label: d.path || d.name })),
          ]}
        />
      )}
      <TextAreaField
        size="lg"
        name="description"
        label="Description"
        rows={4}
        value={form.description}
        onChange={(event) => set({ description: event.target.value })}
      />
    </StructureDialog>
  );
}

/** Give the task to someone, or put it back in its department's queue; a handover note is a comment. */
export function HandOverDialog({
  open,
  workspaceSlug,
  meta,
  detail,
  toQueue,
  onClose,
  onSaved,
}: TTaskDialogProps & { toQueue: boolean }) {
  const task = detail.task;
  const choices = ownerChoices(meta, !!task.owner_user_id).filter((p) => p.user_id !== task.owner_user_id);
  const [owner, setOwner] = useState(choices[0]?.user_id ?? "");
  const [note, setNote] = useState("");
  const { confirming, run } = useConfirm(open);
  useEffect(() => {
    if (open) {
      setOwner(choices[0]?.user_id ?? "");
      setNote("");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reset each time it opens
  }, [open]);
  const verb = toQueue ? "Put back in the queue" : task.owner_user_id ? "Hand over" : "Assign";

  return (
    <StructureDialog
      open={open}
      title={toQueue ? `Put ${task.key} back in the queue` : `${verb} ${task.key}`}
      submitLabel={confirming ? "Assign anyway" : verb}
      onClose={onClose}
      onSubmit={async () => {
        if (!toQueue && !owner) throw new Error("Choose who owns it.");
        const saved = await run((confirm) =>
          tasksService.change(workspaceSlug, task.id, {
            owner_user_id: toQueue ? null : owner,
            ...(note ? { handover_note: note } : {}),
            confirm,
          })
        );
        onSaved(saved);
        setToast({
          type: "success",
          title: toQueue
            ? `${task.key} is back in the ${saved.task.department?.name ?? "department"} queue.`
            : `${saved.task.owner?.name ?? "The new owner"} owns ${task.key}.`,
        });
      }}
    >
      {toQueue ? (
        <p className="text-body-sm-regular text-secondary">
          Nobody owns it then: it waits in the {task.department_name ?? "department"} queue for someone to take it.
        </p>
      ) : (
        <SelectField<string>
          label="Owner"
          size="md"
          value={owner || null}
          placeholder={choices.length ? "Choose" : "Your role may not assign this task to anyone"}
          onValueChange={(value) => setOwner(value ?? "")}
          options={choices.map((p) => ({ value: p.user_id, label: personLabel(p, meta) }))}
        />
      )}
      <TextAreaField
        size="lg"
        name="handover_note"
        label="Handover note"
        description="Optional: a comment on the task, for whoever has it next."
        rows={3}
        value={note}
        onChange={(event) => setNote(event.target.value)}
      />
    </StructureDialog>
  );
}

/** Every open ticket of one person, to someone else or back to their department queues. */
export function BulkReassignDialog({
  open,
  workspaceSlug,
  meta,
  person,
  onClose,
  onDone,
}: TDialogProps & { person: TTeamosTaskPerson | null; onDone: () => void }) {
  const choices = ownerChoices(meta, true).filter((p) => p.user_id !== person?.user_id);
  const [target, setTarget] = useState(NOBODY);
  const [note, setNote] = useState("");
  const { confirming, run } = useConfirm(open);
  useEffect(() => {
    if (open) {
      setTarget(NOBODY);
      setNote("");
    }
  }, [open]);
  const to = target === NOBODY ? null : target;
  const preview = useSWR(
    open && person ? ["TEAMOS_BULK_PREVIEW", workspaceSlug, person.user_id, to] : null,
    () => tasksService.bulkReassign(workspaceSlug, { from_user_id: person!.user_id, to_user_id: to, dry_run: true }),
    { revalidateOnFocus: false }
  );
  const moving = preview.data?.tasks ?? [];

  return (
    <StructureDialog
      open={open}
      title={`Move the open tickets of ${person?.name ?? "someone"}`}
      submitLabel={confirming ? "Move anyway" : `Move ${plural(moving.length, "ticket")}`}
      onClose={onClose}
      onSubmit={async () => {
        if (!person) return;
        const answer = await run((confirm) =>
          tasksService.bulkReassign(workspaceSlug, {
            from_user_id: person.user_id,
            to_user_id: to,
            ...(note ? { handover_note: note } : {}),
            confirm,
          })
        );
        setToast({
          type: "success",
          title: `Moved ${plural(answer.moved, "ticket")} of ${person.name} to ${answer.to_name ?? "their department queues"}.`,
        });
        onDone();
      }}
    >
      <SelectField<string>
        label="To"
        size="md"
        value={target}
        onValueChange={(value) => setTarget(value ?? NOBODY)}
        options={[
          { value: NOBODY, label: "Back to their department queues" },
          ...choices.map((p) => ({ value: p.user_id, label: personLabel(p, meta) })),
        ]}
      />
      {preview.error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {toTeamosError(preview.error).message}
        </p>
      )}
      {preview.data && (
        <div className="flex flex-col gap-1 text-body-sm-regular">
          <p className="text-secondary">
            {moving.length ? `These move: ${moving.map((t) => `${t.key} ${t.name}`).join("; ")}.` : "Nothing moves."}
          </p>
          {preview.data.skipped.length > 0 && (
            <p className="text-tertiary">
              {`These stay: ${preview.data.skipped.map((t) => `${t.key} (${t.reason})`).join("; ")}`}
            </p>
          )}
        </div>
      )}
      <TextAreaField
        size="lg"
        name="handover_note"
        label="Handover note"
        description="Optional: a comment on each ticket."
        rows={3}
        value={note}
        onChange={(event) => setNote(event.target.value)}
      />
    </StructureDialog>
  );
}

/** Save the filters shown now under a name, to open them again from the Tasks page. */
export function SaveFilterDialog({
  open,
  workspaceSlug,
  filter,
  onClose,
  onDone,
}: {
  open: boolean;
  workspaceSlug: string;
  filter: Record<string, string>;
  onClose: () => void;
  onDone: () => void;
}) {
  const [name, setName] = useState("");
  const [pinned, setPinned] = useState(false);
  useEffect(() => {
    if (open) {
      setName("");
      setPinned(false);
    }
  }, [open]);
  return (
    <StructureDialog
      open={open}
      title="Save this filter"
      submitLabel="Save"
      onClose={onClose}
      onSubmit={async () => {
        await tasksService.saveFilter(workspaceSlug, { name, filter, pinned });
        setToast({ type: "success", title: `Saved the filter "${name.trim()}".` });
        onDone();
      }}
    >
      <InputField
        size="lg"
        orientation="vertical"
        name="filter_name"
        label="Name"
        required
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      <CheckboxField
        size="md"
        label="Pinned"
        description="Pinned filters come first."
        checked={pinned}
        onCheckedChange={(checked) => setPinned(checked)}
      />
    </StructureDialog>
  );
}
