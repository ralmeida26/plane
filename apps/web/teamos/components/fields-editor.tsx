/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * The fields a work item template, a task type or an intake template asks for: a row each, with its name, type,
 * options and whether it is required, moved up and down, removed, or picked from the workspace's own fields
 * (apps/api/plane/teamos/company_fields.py checks them). A field belongs to the workspace: a new name adds one.
 */

import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { RowActions } from "@/teamos/components/structure/common";
import type { TTeamosTemplateField, TTeamosTemplateFieldInput, TTeamosWorkspaceField } from "@/teamos/types";

export type TFieldRow = {
  /** Keeps the row's place in the list while rows move. */
  uid: string;
  /** One of the workspace's fields, or none for a new one. */
  fieldId: string | null;
  label: string;
  type: string;
  options: string;
  required: boolean;
};

let rows = 0;
export const rowId = () => `row-${(rows += 1)}`;

const splitOptions = (text: string) =>
  text
    .split(",")
    .map((option) => option.trim())
    .filter(Boolean);

/** The rows of fields as they are saved. */
export const fieldRowsOf = (fields: TTeamosTemplateField[]): TFieldRow[] =>
  fields.map((field) => ({
    uid: rowId(),
    fieldId: field.field_id,
    label: field.label,
    type: field.type,
    options: field.options.map((option) => option.label).join(", "),
    required: field.required,
  }));

/** The rows as the server takes them. */
export const fieldsInput = (list: TFieldRow[]): TTeamosTemplateFieldInput[] =>
  list.map((row) =>
    row.fieldId
      ? {
          field_id: row.fieldId,
          required: row.required,
          options: row.type === "choice" ? splitOptions(row.options) : undefined,
        }
      : { label: row.label, type: row.type, options: splitOptions(row.options), required: row.required }
  );

export function FieldsEditor({
  legend,
  empty,
  note,
  value,
  onChange,
  workspaceFields,
  fieldTypes,
}: {
  legend: string;
  /** Said when there are no fields. */
  empty: string;
  /** Said under the rows. */
  note: string;
  value: TFieldRow[];
  onChange: (next: TFieldRow[]) => void;
  workspaceFields: TTeamosWorkspaceField[];
  fieldTypes: Record<string, string>;
}) {
  const setRow = (index: number, change: Partial<TFieldRow>) =>
    onChange(value.map((row, i) => (i === index ? { ...row, ...change } : row)));
  const move = (index: number, by: -1 | 1) => {
    const next = [...value];
    [next[index], next[index + by]] = [next[index + by], next[index]];
    onChange(next);
  };
  const used = new Set(value.map((row) => row.fieldId).filter(Boolean));
  const unused = workspaceFields.filter((field) => !used.has(field.id));

  return (
    <fieldset className="flex flex-col gap-3">
      <legend className="text-body-sm-medium text-primary">{legend}</legend>
      {value.length === 0 && <p className="text-body-sm-regular text-tertiary">{empty}</p>}
      {value.map((row, index) => (
        <div key={row.uid} className="flex flex-wrap items-end gap-2">
          <div className="min-w-40 flex-1">
            <InputField
              size="md"
              orientation="vertical"
              name={`field-${index}`}
              label={`Field ${index + 1}`}
              placeholder="Workshop name"
              value={row.label}
              disabled={Boolean(row.fieldId)}
              onChange={(event) => setRow(index, { label: event.target.value })}
            />
          </div>
          <div className="w-32">
            <SelectField<string>
              label="Type"
              width="fit"
              size="md"
              value={row.type}
              disabled={Boolean(row.fieldId)}
              onValueChange={(type) => setRow(index, { type: type ?? "text" })}
              options={Object.entries(fieldTypes).map(([type, label]) => ({ value: type, label }))}
            />
          </div>
          {row.type === "choice" && (
            <div className="min-w-40 flex-1">
              <InputField
                size="md"
                orientation="vertical"
                name={`options-${index}`}
                label="Options (comma between)"
                placeholder="Motor, Property"
                value={row.options}
                onChange={(event) => setRow(index, { options: event.target.value })}
              />
            </div>
          )}
          <CheckboxField
            size="md"
            label="Required"
            checked={row.required}
            onCheckedChange={(checked) => setRow(index, { required: checked })}
          />
          <RowActions>
            <Button
              variant="ghost"
              size="sm"
              stretch="auto"
              label="Up"
              aria-label={`Move field ${index + 1} up`}
              disabled={index === 0}
              onClick={() => move(index, -1)}
            />
            <Button
              variant="ghost"
              size="sm"
              stretch="auto"
              label="Down"
              aria-label={`Move field ${index + 1} down`}
              disabled={index === value.length - 1}
              onClick={() => move(index, 1)}
            />
            <Button
              variant="ghost"
              size="sm"
              stretch="auto"
              label="Remove"
              aria-label={`Remove field ${index + 1}`}
              onClick={() => onChange(value.filter((_, i) => i !== index))}
            />
          </RowActions>
        </div>
      ))}
      <div className="flex flex-wrap items-end gap-2">
        <Button
          variant="secondary"
          size="sm"
          stretch="auto"
          label="Add a field"
          onClick={() =>
            onChange([...value, { uid: rowId(), fieldId: null, label: "", type: "text", options: "", required: false }])
          }
        />
        {unused.length > 0 && (
          <div className="w-64">
            <SelectField<string>
              label="Use a field of this workspace"
              width="fit"
              size="md"
              placeholder="Choose a field"
              value={null}
              onValueChange={(id) => {
                const field = unused.find((f) => f.id === id);
                if (!field) return;
                onChange([
                  ...value,
                  {
                    uid: rowId(),
                    fieldId: field.id,
                    label: field.label,
                    type: field.type,
                    options: field.options.map((option) => option.label).join(", "),
                    required: false,
                  },
                ]);
              }}
              options={unused.map((field) => ({ value: field.id, label: field.label }))}
            />
          </div>
        )}
      </div>
      <p className="text-body-xs-regular text-tertiary">{note}</p>
    </fieldset>
  );
}
