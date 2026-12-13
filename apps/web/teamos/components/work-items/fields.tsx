/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * "Fields" in a work item's properties (Plane's sidebar, on the work item's page and in its peek view): the
 * fields of the template it was made from, with their values, which whoever may edit the work item changes in
 * place. A marked line in components/issues/issue-detail/sidebar-sections.tsx renders it; a work item made
 * without a template has no fields, and nothing is shown.
 */

import { useState } from "react";
import useSWR from "swr";
import {
  CalendarOutline,
  DropdownOutline,
  HashOutline,
  TextOutline,
  ToggleOnOutline,
  UserOutline,
} from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { SidebarPropertyListItem } from "@/components/common/layout/sidebar/property-list-item";
import { IssueDetailSidebarGroup } from "@/components/issues/issue-detail/sidebar-group";
import { toTeamosError } from "@/teamos/services/api.service";
import { TeamosWorkItemsService } from "@/teamos/services/work-items.service";
import type { TTeamosWorkItemField } from "@/teamos/types";
import { inputType } from "@/teamos/components/field-input";

const service = new TeamosWorkItemsService();
const ICONS = {
  text: TextOutline,
  number: HashOutline,
  date: CalendarOutline,
  datetime: CalendarOutline,
  choice: DropdownOutline,
  person: UserOutline,
  checkbox: ToggleOnOutline,
};
const control =
  "h-8 w-full rounded-md border border-transparent bg-transparent px-2 text-body-xs-regular text-primary hover:border-subtle focus:border-accent-strong focus:outline-none disabled:cursor-not-allowed";

function FieldValue({
  field,
  disabled,
  save,
}: {
  field: TTeamosWorkItemField;
  disabled: boolean;
  save: (value: string | boolean | null) => Promise<void>;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const shown = draft ?? (typeof field.value === "string" ? field.value : "");
  const commit = async () => {
    if (draft === null) return;
    if (draft !== (field.value ?? "")) await save(draft);
    setDraft(null);
  };

  if (field.type === "choice")
    return (
      <select
        aria-label={field.label}
        className={control}
        disabled={disabled}
        value={typeof field.value === "string" ? field.value : ""}
        onChange={(event) => void save(event.target.value || null)}
      >
        <option value="">—</option>
        {field.options.map((option) => (
          <option key={option.id} value={option.id}>
            {option.label}
          </option>
        ))}
      </select>
    );
  if (field.type === "checkbox")
    return (
      <input
        type="checkbox"
        aria-label={field.label}
        disabled={disabled}
        checked={field.value === true}
        onChange={(event) => void save(event.target.checked)}
      />
    );
  if (field.type === "person")
    return <span className="px-2 text-body-xs-regular text-primary">{field.text || "—"}</span>;
  return (
    <input
      aria-label={field.label}
      className={control}
      disabled={disabled}
      type={inputType(field.type)}
      placeholder="—"
      value={shown}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={() => void commit()}
      onKeyDown={(event) => {
        if (event.key === "Enter") event.currentTarget.blur();
        if (event.key === "Escape") setDraft(null);
      }}
    />
  );
}

export function TeamosWorkItemFields({
  workspaceSlug,
  projectId,
  issueId,
  disabled,
}: {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  disabled: boolean;
}) {
  const key = workspaceSlug && projectId && issueId ? `TEAMOS_FIELDS_${workspaceSlug}_${projectId}_${issueId}` : null;
  const { data, mutate } = useSWR(key, () => service.fields(workspaceSlug, projectId, issueId));
  if (!data || data.length === 0) return null;

  const save = async (field: TTeamosWorkItemField, value: string | boolean | null) => {
    try {
      const fields = await service.change(workspaceSlug, projectId, issueId, { [field.key]: value });
      await mutate(fields, { revalidate: false });
    } catch (failure) {
      setToast({ type: "error", title: `${field.label} not saved`, message: toTeamosError(failure).message });
      await mutate();
    }
  };

  return (
    <>
      <div className="w-full border-t border-subtle" />
      <IssueDetailSidebarGroup label="Fields">
        {data.map((field) => (
          <SidebarPropertyListItem key={field.field_id} icon={ICONS[field.type]} label={field.label}>
            <FieldValue field={field} disabled={disabled} save={(value) => save(field, value)} />
          </SidebarPropertyListItem>
        ))}
      </IssueDetailSidebarGroup>
    </>
  );
}
