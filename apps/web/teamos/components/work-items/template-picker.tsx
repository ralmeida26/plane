/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * A project's work item templates in Plane's "Create new work item" form: a "Template" picker between the title
 * and the description, and the picked template's fields. Rebuilt from test-plane's static/apps.js, which reached
 * into Plane's form from outside; here a marked line in components/issues/issue-modal/form.tsx renders it inside
 * Plane's own form (react-hook-form), so it sets the form's values as Plane's own controls do.
 *
 * Picking a template sets what it sets: the title (with the fields' values put in its {placeholders} while the
 * title is still the template's), the description, the state, the priority, the labels and the assignees (the
 * holder of its role, for a role rule). The project's default template is picked when the form opens, and the
 * last pick again after "Create more"; that automatic pick leaves alone what the person already set. The fields'
 * values go with Plane's own create request as "teamos" ({template_id, values}), and the server stores them as
 * data (apps/api/plane/teamos/work_items.py) or refuses them with the reason, which Plane's form shows. The
 * template's rules (its required fields, its assignee rule) are said under the picker and checked by the server
 * (apps/api/plane/teamos/create_rules.py). In a draft's form the picker is there too: "Add to project" sends the
 * values; saving the draft does not keep them.
 */

import { useEffect, useRef } from "react";
import type { MutableRefObject } from "react";
import { useParams } from "next/navigation";
import { useFormContext } from "react-hook-form";
import useSWR from "swr";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import type { EditorRefApi } from "@plane/editor";
import type { TIssue } from "@plane/types";
import { TeamosTemplatesService } from "@/teamos/services/templates.service";
import type { TTeamosCreateFields, TTeamosTemplate } from "@/teamos/types";
import { inputType } from "@/teamos/components/field-input";

const service = new TeamosTemplatesService();
const NONE = "none";

type TForm = TIssue & { teamos?: TTeamosCreateFields };

/** The template's title with each {key} or {label} it names replaced by that field's value, when it has one. */
export function titleFor(template: TTeamosTemplate, values: Record<string, string>): string {
  return (template.title ?? "").replaceAll(/\{([^{}]+)\}/g, (whole, name: string) => {
    const wanted = name.trim().toLowerCase();
    const field = template.fields.find((f) => f.key === wanted || f.label.toLowerCase() === wanted);
    const value = field ? (values[field.key] ?? "").trim() : "";
    return value || whole;
  });
}

/** What the template requires of a new work item, in words; empty when it requires nothing. */
export function rulesOf(template: TTeamosTemplate): string {
  const said: string[] = [];
  if (template.fields.some((f) => f.required)) said.push("Fields marked * are required.");
  const roles = template.assignee_roles.map((role) => {
    const names = role.holders.map((h) => h.name);
    return names.length ? `the ${role.name} (${names.join(" or ")})` : `the ${role.name} (nobody holds it today)`;
  });
  if (roles.length)
    said.push(
      template.assignee_required
        ? `It must be assigned to ${roles.join(" or ")}.`
        : `Only ${roles.join(" or ")} may be assigned.`
    );
  else if (template.assignee_required) said.push("It must be assigned to somebody.");
  return said.join(" ");
}

const emptyHtml = (html: string | undefined) => !html || html.replaceAll(/<[^>]*>/g, "").trim() === "";

export function TeamosTemplatePicker({
  projectId,
  editorRef,
}: {
  projectId: string | null | undefined;
  editorRef: MutableRefObject<EditorRefApi | null>;
}) {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { watch, setValue, getValues } = useFormContext<TForm>();
  const { data } = useSWR(slug && projectId ? `TEAMOS_TEMPLATES_${slug}_${projectId}` : null, () =>
    service.list(slug, projectId ?? "")
  );
  const templates = data?.templates ?? [];
  const chosen = watch("teamos");
  const template = templates.find((t) => t.id === chosen?.template_id) ?? null;
  const lastPick = useRef<string | null>(null);
  const autoTitle = useRef("");

  const apply = (next: TTeamosTemplate | null, picked: boolean) => {
    const current = getValues();
    const how = { shouldDirty: picked };
    setValue("teamos", { template_id: next?.id ?? null, values: {} }, how);
    lastPick.current = next?.id ?? null;
    if (!next) return;
    if (next.title && (picked || !current.name || current.name === autoTitle.current)) {
      autoTitle.current = titleFor(next, {}).slice(0, 255);
      setValue("name", autoTitle.current, how);
    }
    if (next.description_html && (picked || emptyHtml(current.description_html))) {
      setValue("description_html", next.description_html, how);
      editorRef.current?.setEditorValue(next.description_html);
    }
    if (next.state_id && (picked || !current.state_id)) setValue("state_id", next.state_id, how);
    if (next.priority && (picked || !current.priority || current.priority === "none"))
      setValue("priority", next.priority as TIssue["priority"], how);
    if (next.label_ids.length && (picked || !current.label_ids?.length)) setValue("label_ids", next.label_ids, how);
    const assignees = next.assignee_role_ids.length ? (next.assignee_allowed ?? []) : next.assignee_ids;
    if (assignees.length && (picked || !current.assignee_ids?.length)) setValue("assignee_ids", assignees, how);
  };

  // When the templates arrive, and whenever Plane's form drops our values (after "Create more", or when the
  // project changes): the last pick again if the project still has it, else the project's default.
  const stale = Boolean(chosen?.template_id) && Boolean(data) && template === null;
  useEffect(() => {
    if (!data || (chosen && !stale)) return;
    const again = templates.find((t) => t.id === lastPick.current);
    apply(again ?? templates.find((t) => t.is_default) ?? null, false);
    // oxlint-disable-next-line eslint-plugin-react-hooks/exhaustive-deps
  }, [data, chosen === undefined, stale]);

  if (!data || templates.length === 0) return null;
  const values = chosen?.values ?? {};
  const setField = (key: string, value: string) => {
    const next = { ...values, [key]: value };
    setValue("teamos", { template_id: chosen?.template_id ?? null, values: next }, { shouldDirty: true });
    if (template?.title && getValues("name") === autoTitle.current) {
      autoTitle.current = titleFor(template, next).slice(0, 255);
      setValue("name", autoTitle.current, { shouldDirty: true });
    }
  };
  const hasDefault = templates.some((t) => t.is_default);
  const rules = template ? rulesOf(template) : "";

  return (
    <div className="mb-3 flex flex-col gap-3" data-teamos="template">
      <div className="max-w-sm">
        <SelectField<string>
          label="Template"
          size="md"
          value={chosen?.template_id ?? NONE}
          hint={template?.about ?? undefined}
          onValueChange={(value) => apply(templates.find((t) => t.id === value) ?? null, true)}
          options={[
            ...(hasDefault ? [] : [{ value: NONE, label: "No template" }]),
            ...templates.map((t) => ({ value: t.id, label: t.is_default ? `${t.name} (default)` : t.name })),
          ]}
        />
      </div>
      {rules && <p className="text-caption-md-regular text-tertiary">{rules}</p>}
      {template && template.fields.length > 0 && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {template.fields.map((field) => {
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
                  onValueChange={(choice) => setField(field.key, choice ?? "")}
                  options={field.options.map((option) => ({ value: option.id, label: option.label }))}
                />
              );
            return (
              <InputField
                key={field.field_id}
                size="md"
                orientation="vertical"
                name={`teamos-${field.key}`}
                label={label}
                type={inputType(field.type)}
                value={value}
                onChange={(event) => setField(field.key, event.target.value)}
              />
            );
          })}
        </div>
      )}
    </div>
  );
}
