/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { TextAreaField } from "@makeplane/propel/components/text-area-field";
import { setToast } from "@plane/blocks/toast";
import { FieldsEditor, fieldRowsOf, fieldsInput } from "@/teamos/components/fields-editor";
import type { TFieldRow } from "@/teamos/components/fields-editor";
import { RowActions, StructureDialog, StructureTable, cell } from "@/teamos/components/structure/common";
import { adminService } from "@/teamos/services/admin.service";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosIntakeTemplate, TTeamosIntakeTemplateInput, TTeamosIntakeTemplates } from "@/teamos/types";

type TForm = { name: string; description: string; title: string; fields: TFieldRow[]; firstTypeIds: string[] };
const BLANK: TForm = { name: "", description: "", title: "", fields: [], firstTypeIds: [] };

function formOf(template: TTeamosIntakeTemplate): TForm {
  return {
    name: template.name,
    description: template.description ?? "",
    title: template.title_pattern,
    fields: fieldRowsOf(template.fields),
    firstTypeIds: template.first_types.map((t) => t.id),
  };
}

const inputOf = (form: TForm): TTeamosIntakeTemplateInput => ({
  name: form.name,
  description: form.description.trim() || null,
  title_pattern: form.title,
  fields: fieldsInput(form.fields),
  first_type_ids: form.firstTypeIds,
});

/** The placeholders the title may use: a field's key, or its name. */
const keyOf = (label: string) =>
  label
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_|_$/g, "");

function IntakeDialog({
  data,
  template,
  onClose,
  save,
}: {
  data: TTeamosIntakeTemplates;
  template: TTeamosIntakeTemplate | "new" | null;
  onClose: () => void;
  save: (input: TTeamosIntakeTemplateInput) => Promise<void>;
}) {
  const [form, setForm] = useState<TForm>(BLANK);
  const [openedFor, setOpenedFor] = useState<TTeamosIntakeTemplate | "new" | null>(null);
  if (template !== openedFor) {
    setOpenedFor(template);
    setForm(template && template !== "new" ? formOf(template) : BLANK);
  }
  const current = template && template !== "new" ? template : null;
  const set = (change: Partial<TForm>) => setForm((now) => ({ ...now, ...change }));
  const keys = form.fields
    .map((row) => data.options.fields.find((f) => f.id === row.fieldId)?.key ?? keyOf(row.label))
    .filter(Boolean);

  return (
    <StructureDialog
      open={template !== null}
      title={current ? `Edit the intake template "${current.name}"` : "Add an intake template"}
      submitLabel={current ? "Save changes" : "Add the intake template"}
      onClose={onClose}
      onSubmit={() => save(inputOf(form))}
    >
      <InputField
        size="lg"
        orientation="vertical"
        name="name"
        label="Name"
        placeholder="Claim notification"
        value={form.name}
        onChange={(event) => set({ name: event.target.value })}
      />
      <TextAreaField
        size="lg"
        label="What it is for (shown in the intake form)"
        name="description"
        rows={2}
        value={form.description}
        onChange={(event) => set({ description: event.target.value })}
      />
      <FieldsEditor
        legend="Fields the intake asks for"
        empty="No fields: the intake has a title alone."
        note="A field belongs to the workspace: a task type or template that names a field with the same name uses the same one, with its options."
        value={form.fields}
        onChange={(fields) => set({ fields })}
        workspaceFields={data.options.fields}
        fieldTypes={data.options.field_types}
      />
      <InputField
        size="lg"
        orientation="vertical"
        name="title_pattern"
        label="Title of the record"
        placeholder="Claim {claim_number}"
        description={
          keys.length
            ? `A field's value goes in with its key in braces: ${keys.map((k) => `{${k}}`).join(", ")}.`
            : "Add fields to put their values in the title, with the field's key in braces."
        }
        value={form.title}
        onChange={(event) => set({ title: event.target.value })}
      />
      <fieldset className="flex flex-col gap-2">
        <legend className="text-body-sm-medium text-primary">First task type(s)</legend>
        {data.options.task_types.length === 0 && (
          <p className="text-body-sm-regular text-tertiary">No task types yet: add one on the Task types tab.</p>
        )}
        {data.options.task_types.map((type) => (
          <CheckboxField
            key={type.id}
            size="md"
            label={type.name}
            description={type.has_department ? undefined : "No default department: give it one to start an intake."}
            disabled={!type.has_department && !form.firstTypeIds.includes(type.id)}
            checked={form.firstTypeIds.includes(type.id)}
            onCheckedChange={(checked) =>
              set({
                firstTypeIds: checked
                  ? [...form.firstTypeIds, type.id]
                  : form.firstTypeIds.filter((id) => id !== type.id),
              })
            }
          />
        ))}
        <p className="text-body-xs-regular text-tertiary">
          An intake opens a record (a work item of the Tasks project) and, under it, a task of each type chosen, in that
          type&apos;s default department.
        </p>
      </fieldset>
    </StructureDialog>
  );
}

/**
 * Admin › Intake templates: what an intake asks for, the record's title and the first task(s) it opens
 * (intake_templates.py); added, changed and retired by whoever may manage the company set-up. Rebuilt from test-plane's
 * "Intake templates" tab (static/admin.html); its key for another system comes with the inbound webhooks.
 */
export function AdminIntakeTemplates({ workspaceSlug }: { workspaceSlug: string }) {
  const read = useSWR(["TEAMOS_INTAKE_TEMPLATES", workspaceSlug], () => adminService.intakeTemplates(workspaceSlug), {
    revalidateOnFocus: false,
  });
  const [editing, setEditing] = useState<TTeamosIntakeTemplate | "new" | null>(null);
  const [retiring, setRetiring] = useState<TTeamosIntakeTemplate | null>(null);

  if (read.error)
    return (
      <p role="alert" className="text-body-sm-regular text-danger-primary">
        The intake templates could not be read: {toTeamosError(read.error).message}
      </p>
    );
  const data = read.data;
  if (!data) return <p className="text-body-sm-regular text-tertiary">Reading the intake templates…</p>;

  const save = async (input: TTeamosIntakeTemplateInput) => {
    if (editing && editing !== "new") await adminService.changeIntakeTemplate(workspaceSlug, editing.id, input);
    else await adminService.addIntakeTemplate(workspaceSlug, input);
    setToast({
      type: "success",
      title: editing && editing !== "new" ? "Saved the intake template" : "Added the intake template",
    });
    await read.mutate();
  };

  return (
    <section aria-labelledby="admin-intake" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex max-w-3xl flex-col gap-1">
          <h2 id="admin-intake" className="text-body-md-medium text-primary">
            Intake templates
          </h2>
          <p className="text-body-sm-regular text-secondary">
            An intake template opens a record and its first task(s), from the &quot;New intake&quot; form on the Tasks
            page.
          </p>
        </div>
        {data.can_edit && (
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label="Add an intake template"
            disabled={data.options.task_types.length === 0}
            onClick={() => setEditing("new")}
          />
        )}
      </div>
      {data.can_edit && data.options.task_types.length === 0 && (
        <p className="text-body-sm-regular text-tertiary">
          Add a task type first: an intake template opens a task of one.
        </p>
      )}
      <StructureTable
        head={["Name", "Title of the record", "Fields", "First task type(s)", ""]}
        empty="No intake templates yet."
      >
        {data.templates.map((template) => (
          <tr key={template.id} aria-label={template.name}>
            <td className={cell}>
              <div className="flex flex-col">
                <span className="text-body-sm-medium">{template.name}</span>
                {template.description && (
                  <span className="text-body-xs-regular text-tertiary">{template.description}</span>
                )}
              </div>
            </td>
            <td className={cell}>{template.title_pattern}</td>
            <td className={cell}>
              {template.fields.length === 0
                ? "No fields"
                : template.fields.map((f) => `${f.label}${f.required ? " (required)" : ""}`).join(", ")}
            </td>
            <td className={cell}>{template.first_types.map((t) => t.name).join(", ") || "—"}</td>
            <td className={cell}>
              {data.can_edit && (
                <RowActions>
                  <Button
                    variant="ghost"
                    size="sm"
                    stretch="auto"
                    label="Edit"
                    aria-label={`Edit ${template.name}`}
                    onClick={() => setEditing(template)}
                  />
                  <Button
                    variant="ghost"
                    size="sm"
                    stretch="auto"
                    label="Retire"
                    aria-label={`Retire ${template.name}`}
                    onClick={() => setRetiring(template)}
                  />
                </RowActions>
              )}
            </td>
          </tr>
        ))}
      </StructureTable>
      <IntakeDialog data={data} template={editing} onClose={() => setEditing(null)} save={save} />
      <StructureDialog
        open={retiring !== null}
        title={retiring ? `Retire the intake template "${retiring.name}"?` : ""}
        submitLabel="Retire the intake template"
        danger
        onClose={() => setRetiring(null)}
        onSubmit={async () => {
          if (!retiring) return;
          const answer = await adminService.retireIntakeTemplate(workspaceSlug, retiring.id);
          setToast({ type: "success", title: "Retired the intake template", message: answer.message });
          await read.mutate();
        }}
      >
        <p className="text-body-sm-regular text-secondary">
          Nobody can start this intake any more. The records it already opened stay as they are.
        </p>
      </StructureDialog>
    </section>
  );
}
