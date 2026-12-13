/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * A project's work item templates, under "Templates" in Plane's project settings: the list, and the editor an
 * admin of the project (or of the workspace) adds, changes and removes them with (apps/api/plane/teamos/
 * work_item_templates.py). Picking a template in Plane's create form comes with a later row of the plan.
 */

import { useState } from "react";
import useSWR from "swr";
import { Badge } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { TextAreaField } from "@makeplane/propel/components/text-area-field";
import { setToast } from "@plane/blocks/toast";
import { renderFormattedDate } from "@plane/utils";
import { FieldsEditor, fieldRowsOf, fieldsInput } from "@/teamos/components/fields-editor";
import type { TFieldRow } from "@/teamos/components/fields-editor";
import { PageError } from "@/teamos/components/page-error";
import { RowActions, StructureDialog, StructureTable, cell } from "@/teamos/components/structure/common";
import { toTeamosError } from "@/teamos/services/api.service";
import { TeamosTemplatesService } from "@/teamos/services/templates.service";
import type { TTeamosTemplate, TTeamosTemplateInput, TTeamosTemplates } from "@/teamos/types";

const service = new TeamosTemplatesService();
const NONE = "none";
const PRIORITIES: [string, string][] = [
  ["urgent", "Urgent"],
  ["high", "High"],
  ["medium", "Medium"],
  ["low", "Low"],
  ["none", "None"],
];

// ---- the description: lines of text, "- " for a bullet and "# " for a heading ---------------------------
const escape = (text: string) =>
  text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");

/** The description as the editor's text: a line per paragraph, "- " before a list item, "# " before a heading. */
export function descriptionToText(html: string | null): string {
  if (!html) return "";
  const doc = new DOMParser().parseFromString(html, "text/html");
  const lines: string[] = [];
  doc.body.querySelectorAll("p, li, h1, h2, h3").forEach((node) => {
    if (node.tagName === "P" && node.closest("li")) return;
    const text = (node.textContent ?? "").replaceAll(/\s+/g, " ").trim();
    if (!text) return;
    if (node.tagName === "LI") lines.push(`- ${text}`);
    else if (node.tagName.startsWith("H")) lines.push(`# ${text}`);
    else lines.push(text);
  });
  return lines.join("\n");
}

/** The editor's text as the description Plane's editor shows: paragraphs, bulleted lists and headings. */
export function textToDescription(text: string): string | null {
  const out: string[] = [];
  let list: string[] = [];
  const flush = () => {
    if (list.length) out.push(`<ul>${list.map((item) => `<li><p>${escape(item)}</p></li>`).join("")}</ul>`);
    list = [];
  };
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    if (line.startsWith("- ")) {
      list.push(line.slice(2).trim());
      continue;
    }
    flush();
    out.push(line.startsWith("# ") ? `<h2>${escape(line.slice(2).trim())}</h2>` : `<p>${escape(line)}</p>`);
  }
  flush();
  return out.length ? out.join("") : null;
}

// ---- the editor's form ----------------------------------------------------------------------------------
type TAssign = "anyone" | "people" | "role";

type TForm = {
  name: string;
  about: string;
  isDefault: boolean;
  title: string;
  description: string;
  stateId: string;
  priority: string;
  labelIds: string[];
  assign: TAssign;
  assigneeIds: string[];
  roleId: string;
  assigneeRequired: boolean;
  fields: TFieldRow[];
};

const BLANK: TForm = {
  name: "",
  about: "",
  isDefault: false,
  title: "",
  description: "",
  stateId: NONE,
  priority: NONE,
  labelIds: [],
  assign: "anyone",
  assigneeIds: [],
  roleId: NONE,
  assigneeRequired: false,
  fields: [],
};

function formOf(template: TTeamosTemplate): TForm {
  return {
    name: template.name,
    about: template.about ?? "",
    isDefault: template.is_default,
    title: template.title ?? "",
    description: descriptionToText(template.description_html),
    stateId: template.state_id ?? NONE,
    priority: template.priority ?? NONE,
    labelIds: template.label_ids,
    assign: template.assignee_role_ids.length ? "role" : template.assignee_ids.length ? "people" : "anyone",
    assigneeIds: template.assignee_ids,
    roleId: template.assignee_role_ids[0] ?? NONE,
    assigneeRequired: template.assignee_required,
    fields: fieldRowsOf(template.fields),
  };
}

function inputOf(form: TForm): TTeamosTemplateInput {
  return {
    name: form.name,
    about: form.about.trim() || null,
    is_default: form.isDefault,
    title: form.title.trim() || null,
    description_html: textToDescription(form.description),
    state_id: form.stateId === NONE ? null : form.stateId,
    priority: form.priority === NONE ? null : form.priority,
    label_ids: form.labelIds,
    assignee_ids: form.assign === "people" ? form.assigneeIds : [],
    assignee_required: form.assigneeRequired,
    assignee_role_ids: form.assign === "role" && form.roleId !== NONE ? [form.roleId] : [],
    fields: fieldsInput(form.fields),
  };
}

const toggle = (list: string[], id: string, on: boolean) => (on ? [...list, id] : list.filter((x) => x !== id));

// ---- the editor -----------------------------------------------------------------------------------------
function TemplateDialog({
  data,
  template,
  onClose,
  save,
}: {
  data: TTeamosTemplates;
  template: TTeamosTemplate | "new" | null;
  onClose: () => void;
  save: (input: TTeamosTemplateInput) => Promise<void>;
}) {
  const [form, setForm] = useState<TForm>(BLANK);
  const [openedFor, setOpenedFor] = useState<TTeamosTemplate | "new" | null>(null);
  if (template !== openedFor) {
    setOpenedFor(template);
    setForm(template && template !== "new" ? formOf(template) : BLANK);
  }
  const set = (change: Partial<TForm>) => setForm((current) => ({ ...current, ...change }));
  const { options, field_types: fieldTypes } = data;
  const role = options.roles.find((r) => r.id === form.roleId);
  const keys = form.fields.map((row) => options.fields.find((f) => f.id === row.fieldId)?.key).filter(Boolean);

  return (
    <StructureDialog
      open={template !== null}
      title={template && template !== "new" ? `Edit "${template.name}"` : "New template"}
      submitLabel={template && template !== "new" ? "Save changes" : "Add the template"}
      onClose={onClose}
      onSubmit={() => save(inputOf(form))}
    >
      <InputField
        size="lg"
        orientation="vertical"
        name="name"
        label="Name"
        placeholder="Workshop survey"
        value={form.name}
        onChange={(event) => set({ name: event.target.value })}
      />
      <InputField
        size="lg"
        orientation="vertical"
        name="about"
        label="What it is for (shown in the create form)"
        placeholder="A survey at a repair workshop"
        value={form.about}
        onChange={(event) => set({ about: event.target.value })}
      />
      <CheckboxField
        size="md"
        label="Default for this project"
        description="Picked for every new work item of the project."
        checked={form.isDefault}
        onCheckedChange={(checked) => set({ isDefault: checked })}
      />

      <FieldsEditor
        legend="Fields the work item asks for"
        empty="No fields: the template only fills the title, description and properties."
        note="A field belongs to the workspace: another template that names a field with the same name uses the same one, with its options."
        value={form.fields}
        onChange={(fields) => set({ fields })}
        workspaceFields={options.fields}
        fieldTypes={fieldTypes}
      />

      <InputField
        size="lg"
        orientation="vertical"
        name="title"
        label="Title"
        placeholder="Survey at {workshop_name}"
        description={
          keys.length
            ? `Name a field in braces to put its value in the title: ${keys.map((key) => `{${key}}`).join(", ")}. A new field's name works too, such as {Workshop name}.`
            : "Name a field in braces, such as {Workshop name}, to put its value in the title."
        }
        value={form.title}
        onChange={(event) => set({ title: event.target.value })}
      />
      <TextAreaField
        size="lg"
        name="description"
        label="Description"
        description='What every work item from this template starts with. One line per paragraph; "- " starts a bullet and "# " a heading.'
        rows={5}
        value={form.description}
        onChange={(event) => set({ description: event.target.value })}
      />
      <SelectField<string>
        label="State"
        size="md"
        value={form.stateId}
        onValueChange={(value) => set({ stateId: value ?? NONE })}
        options={[
          { value: NONE, label: "Not set by the template" },
          ...options.states.map((state) => ({ value: state.id, label: state.name })),
        ]}
      />
      <SelectField<string>
        label="Priority"
        size="md"
        value={form.priority}
        onValueChange={(value) => set({ priority: value ?? NONE })}
        options={[
          { value: NONE, label: "Not set by the template" },
          ...PRIORITIES.map(([value, label]) => ({ value, label })),
        ]}
      />
      {options.labels.length > 0 && (
        <fieldset className="flex flex-col gap-2">
          <legend className="text-body-sm-medium text-primary">Labels</legend>
          {options.labels.map((label) => (
            <CheckboxField
              key={label.id}
              size="md"
              label={label.name}
              checked={form.labelIds.includes(label.id)}
              onCheckedChange={(checked) => set({ labelIds: toggle(form.labelIds, label.id, checked) })}
            />
          ))}
        </fieldset>
      )}
      <SelectField<string>
        label="Assignee"
        size="md"
        value={form.assign}
        onValueChange={(value) => set({ assign: (value as TAssign) ?? "anyone" })}
        options={[
          { value: "anyone", label: "Not set by the template" },
          { value: "people", label: "These people" },
          { value: "role", label: "Whoever holds a role of the org chart" },
        ]}
      />
      {form.assign === "people" &&
        (options.people.length ? (
          <fieldset className="flex flex-col gap-2">
            <legend className="text-body-sm-medium text-primary">Assignees</legend>
            {options.people.map((person) => (
              <CheckboxField
                key={person.id}
                size="md"
                label={person.name}
                checked={form.assigneeIds.includes(person.id)}
                onCheckedChange={(checked) => set({ assigneeIds: toggle(form.assigneeIds, person.id, checked) })}
              />
            ))}
          </fieldset>
        ) : (
          <p className="text-body-sm-regular text-tertiary">Nobody in the project can be assigned.</p>
        ))}
      {form.assign === "role" && (
        <SelectField<string>
          label="Role"
          size="md"
          placeholder="Choose a role"
          hint={
            role
              ? role.holders.length
                ? `The create form assigns ${role.holders.map((h) => h.name).join(", ")}, who holds the role today. When the role changes hands on the org chart, the new holder is assigned.`
                : "Nobody holds this role today."
              : undefined
          }
          value={form.roleId === NONE ? null : form.roleId}
          onValueChange={(value) => set({ roleId: value ?? NONE })}
          options={options.roles.map((r) => ({
            value: r.id,
            label: r.department ? `${r.name} · ${r.department}` : r.name,
          }))}
        />
      )}
      <CheckboxField
        size="md"
        label="An assignee is required"
        checked={form.assigneeRequired}
        onCheckedChange={(checked) => set({ assigneeRequired: checked })}
      />
    </StructureDialog>
  );
}

// ---- the list -------------------------------------------------------------------------------------------
function summary(data: TTeamosTemplates, template: TTeamosTemplate): string {
  const parts: string[] = [];
  const state = data.options.states.find((s) => s.id === template.state_id);
  if (state) parts.push(`State ${state.name}`);
  if (template.priority) parts.push(`Priority ${PRIORITIES.find(([key]) => key === template.priority)?.[1]}`);
  const labels = data.options.labels.filter((label) => template.label_ids.includes(label.id));
  if (labels.length) parts.push(`Labels ${labels.map((label) => label.name).join(", ")}`);
  const people = data.options.people.filter((person) => template.assignee_ids.includes(person.id));
  if (people.length) parts.push(`Assignees ${people.map((person) => person.name).join(", ")}`);
  if (template.assignee_roles.length) parts.push(`Assignee: the ${template.assignee_roles[0].name}`);
  if (template.assignee_required) parts.push("Assignee required");
  return parts.join(" · ") || "—";
}

export function TeamosProjectTemplates({ workspaceSlug, projectId }: { workspaceSlug: string; projectId: string }) {
  const key = `TEAMOS_TEMPLATES_${workspaceSlug}_${projectId}`;
  const { data, error, mutate } = useSWR(workspaceSlug && projectId ? key : null, () =>
    service.list(workspaceSlug, projectId)
  );
  const [editing, setEditing] = useState<TTeamosTemplate | "new" | null>(null);

  if (error) return <PageError error={error} />;
  if (!data) return <p className="text-body-sm-regular text-tertiary">Loading the templates…</p>;

  const save = async (input: TTeamosTemplateInput) => {
    if (editing === "new") {
      const added = await service.add(workspaceSlug, projectId, input);
      setToast({ type: "success", title: `Added "${added.name}"` });
    } else if (editing) {
      const saved = await service.change(workspaceSlug, projectId, editing.id, input);
      setToast({ type: "success", title: `Saved "${saved.name}"` });
    }
    await mutate();
  };

  const remove = async (template: TTeamosTemplate) => {
    try {
      const answer = await service.remove(workspaceSlug, projectId, template.id);
      setToast({ type: "success", title: answer.message });
    } catch (failure) {
      setToast({ type: "error", title: "Not removed", message: toTeamosError(failure).message });
    }
    await mutate();
  };

  return (
    <section aria-labelledby="teamos-templates" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex max-w-3xl flex-col gap-1">
          <h2 id="teamos-templates" className="text-body-md-medium text-primary">
            Templates
          </h2>
          <p className="text-body-sm-regular text-secondary">
            Work item templates of the {data.project.name} project ({data.project.identifier}): the title, description,
            properties and fields a new work item starts with.
            {!data.can_edit && " Only an admin of the project, or of the workspace, changes them."}
          </p>
        </div>
        {data.can_edit && (
          <Button variant="primary" size="sm" stretch="auto" label="Add a template" onClick={() => setEditing("new")} />
        )}
      </div>
      <StructureTable
        head={["Template", "Fields", "Sets", "Changed", ...(data.can_edit ? [""] : [])]}
        empty="No templates yet."
      >
        {data.templates.map((template) => (
          <tr key={template.id}>
            <td className={cell}>
              <div className="flex flex-col gap-1">
                <span className="flex items-center gap-2">
                  {template.name}
                  {template.is_default && <Badge variant="neutral" size="sm" label="Default" />}
                </span>
                {template.about && <span className="text-body-xs-regular text-tertiary">{template.about}</span>}
              </div>
            </td>
            <td className={cell}>
              {template.fields.length
                ? template.fields.map((field) => `${field.label}${field.required ? " (required)" : ""}`).join(", ")
                : "—"}
            </td>
            <td className={cell}>{summary(data, template)}</td>
            <td className={cell}>
              {renderFormattedDate(template.updated_at)}
              {template.updated_by_name ? ` · ${template.updated_by_name}` : ""}
            </td>
            {data.can_edit && (
              <td className={cell}>
                <RowActions>
                  <Button
                    variant="ghost"
                    size="sm"
                    stretch="auto"
                    label="Edit"
                    aria-label={`Edit the template ${template.name}`}
                    onClick={() => setEditing(template)}
                  />
                  <Button
                    variant="ghost"
                    size="sm"
                    stretch="auto"
                    label="Remove"
                    aria-label={`Remove the template ${template.name}`}
                    onClick={() => void remove(template)}
                  />
                </RowActions>
              </td>
            )}
          </tr>
        ))}
      </StructureTable>
      <TemplateDialog data={data} template={editing} onClose={() => setEditing(null)} save={save} />
    </section>
  );
}
