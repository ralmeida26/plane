/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import useSWR from "swr";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { RadioGroupField, RadioGroupFieldOption } from "@makeplane/propel/components/radio-group-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { TextAreaField } from "@makeplane/propel/components/text-area-field";
import { StructureDialog } from "@/teamos/components/structure/common";
import { GROUP_LABELS, PRIORITY_LABELS, plural } from "@/teamos/components/tasks/common";
import { dashboardsService } from "@/teamos/services/dashboards.service";
import type {
  TTeamosDashboard,
  TTeamosDashboardChoices,
  TTeamosDashboardInput,
  TTeamosSharing,
  TTeamosWidget,
  TTeamosWidgetFilters,
  TTeamosWidgetInput,
} from "@/teamos/types";

/** A widget's width, in twelfths of the dashboard, and its height, in rows, in words. */
export const WIDTH_WORDS: Record<number, string> = {
  3: "A quarter",
  4: "A third",
  6: "A half",
  8: "Two thirds",
  12: "The full width",
};
export const heightWords = (rows: number) => plural(rows, "row");

export const SHARING_NOTE: Record<TTeamosSharing, string> = {
  private: "Only you see it.",
  workspace: "Every member of the workspace sees it, each with their own figures.",
};

const BLANK_FILTERS: TTeamosWidgetFilters = {
  projects: [],
  state_groups: [],
  priorities: [],
  period: "all",
  assignee: "anyone",
  overdue: false,
};

const toggled = (list: string[], item: string, on: boolean) =>
  on ? [...list.filter((x) => x !== item), item] : list.filter((x) => x !== item);

/** What a widget counts, in words: "Todo, In progress · High · Last 30 days · in CLM". */
export function describeFilters(config: TTeamosWidgetFilters, choices: TTeamosDashboardChoices): string {
  const parts: string[] = [];
  if (config.state_groups.length) parts.push(config.state_groups.map((g) => GROUP_LABELS[g] ?? g).join(", "));
  if (config.priorities.length) parts.push(config.priorities.map((p) => PRIORITY_LABELS[p] ?? p).join(", "));
  if (config.period !== "all") parts.push(choices.periods.find((p) => p.id === config.period)?.label ?? config.period);
  if (config.assignee === "me") parts.push("Assigned to you");
  if (config.assignee === "nobody") parts.push("Assigned to nobody");
  if (config.overdue) parts.push("Overdue");
  if (config.projects.length) {
    const known = new Map(choices.projects.map((p) => [p.id, p.identifier]));
    const named = config.projects.map((id) => known.get(id)).filter((x): x is string => Boolean(x));
    const other = config.projects.length - named.length;
    parts.push(`in ${[...named, ...(other ? [plural(other, "other project")] : [])].join(", ")}`);
  } else parts.push("in all your projects");
  return parts.join(" · ");
}

const numbers = new Intl.NumberFormat();

/** A widget's body: what it counts for the person looking, read when it is shown. */
export function WidgetBody({
  workspaceSlug,
  dashboardId,
  widget,
  choices,
}: {
  workspaceSlug: string;
  dashboardId: string;
  widget: TTeamosWidget;
  choices: TTeamosDashboardChoices;
}) {
  const { data, error } = useSWR(
    `TEAMOS_WIDGET_${widget.id}_${widget.updated_at}`,
    () => dashboardsService.widgetData(workspaceSlug, dashboardId, widget.id),
    { revalidateOnFocus: true }
  );
  return (
    <div className="flex min-h-0 flex-1 flex-col justify-between gap-2">
      {error ? (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          This widget could not be counted: {(error as Error).message}
        </p>
      ) : !data ? (
        <p className="text-body-sm-regular text-tertiary">Counting…</p>
      ) : (
        <div className="flex flex-col gap-1">
          <p className="text-h3-semibold text-primary" aria-label={`${widget.title}: ${data.value}`}>
            {numbers.format(data.value)}
          </p>
          {data.note && <p className="text-body-xs-regular text-secondary">{data.note}</p>}
          {!data.note && data.hidden_projects > 0 && (
            <p className="text-body-xs-regular text-secondary">
              {data.hidden_projects === 1
                ? "1 of its projects is not one of yours, so its work items are not counted here."
                : `${data.hidden_projects} of its projects are not yours, so their work items are not counted here.`}
            </p>
          )}
        </div>
      )}
      <p className="truncate text-body-xs-regular text-tertiary" title={describeFilters(widget.config, choices)}>
        {describeFilters(widget.config, choices)}
      </p>
    </div>
  );
}

/** "New dashboard" and "Edit the dashboard": its name, what it is for, and who sees it. */
export function DashboardDialog({
  open,
  dashboard,
  choices,
  onClose,
  save,
}: {
  open: boolean;
  dashboard: TTeamosDashboard | null;
  choices: TTeamosDashboardChoices;
  onClose: () => void;
  save: (input: TTeamosDashboardInput) => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [sharing, setSharing] = useState<TTeamosSharing>("private");
  useEffect(() => {
    if (!open) return;
    setName(dashboard?.name ?? "");
    setDescription(dashboard?.description ?? "");
    setSharing(dashboard?.sharing ?? "private");
  }, [open, dashboard]);
  const owns = !dashboard || dashboard.mine;
  return (
    <StructureDialog
      open={open}
      title={dashboard ? `Edit "${dashboard.name}"` : "New dashboard"}
      submitLabel={dashboard ? "Save" : "Make the dashboard"}
      onClose={onClose}
      onSubmit={() =>
        save({
          name,
          description: description.trim() || null,
          ...(owns && (!dashboard || sharing !== dashboard.sharing) ? { sharing } : {}),
        })
      }
    >
      <InputField
        size="lg"
        orientation="vertical"
        name="name"
        label="Name"
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      <TextAreaField
        size="lg"
        label="What it is for"
        name="description"
        rows={2}
        value={description}
        onChange={(event) => setDescription(event.target.value)}
      />
      <RadioGroupField
        label="Who sees it"
        name="sharing"
        size="md"
        density="compact"
        value={sharing}
        disabled={!owns}
        hint={owns ? SHARING_NOTE[sharing] : "Only its owner shares it or makes it private."}
        onValueChange={(value) => setSharing(value as TTeamosSharing)}
      >
        {choices.sharing.map((s) => (
          <RadioGroupFieldOption key={s.id} value={s.id} label={s.label} />
        ))}
      </RadioGroupField>
    </StructureDialog>
  );
}

type TWidgetForm = { kind: string; title: string; width: number; height: number; config: TTeamosWidgetFilters };

/** "Add a widget" and "Edit": its kind (when added), title, filters and size. */
export function WidgetDialog({
  open,
  widget,
  choices,
  onClose,
  save,
}: {
  open: boolean;
  widget: TTeamosWidget | null;
  choices: TTeamosDashboardChoices;
  onClose: () => void;
  save: (input: TTeamosWidgetInput) => Promise<void>;
}) {
  const first = choices.kinds[0];
  const [form, setForm] = useState<TWidgetForm>({
    kind: first?.kind ?? "",
    title: "",
    width: first?.width ?? 3,
    height: first?.height ?? 1,
    config: BLANK_FILTERS,
  });
  useEffect(() => {
    if (!open) return;
    setForm(
      widget
        ? { kind: widget.kind, title: widget.title, width: widget.width, height: widget.height, config: widget.config }
        : {
            kind: first?.kind ?? "",
            title: "",
            width: first?.width ?? 3,
            height: first?.height ?? 1,
            config: BLANK_FILTERS,
          }
    );
  }, [open, widget, first]);
  const config = form.config;
  const setConfig = (change: Partial<TTeamosWidgetFilters>) =>
    setForm((f) => ({ ...f, config: { ...f.config, ...change } }));
  const kind = choices.kinds.find((k) => k.kind === form.kind);

  return (
    <StructureDialog
      open={open}
      title={widget ? `Edit "${widget.title}"` : "Add a widget"}
      submitLabel={widget ? "Save" : "Add the widget"}
      onClose={onClose}
      onSubmit={() =>
        save({
          ...(widget ? {} : { kind: form.kind }),
          title: form.title,
          config: form.config,
          width: form.width,
          height: form.height,
        })
      }
    >
      {!widget && (
        <SelectField<string>
          label="Kind"
          width="fit"
          size="md"
          value={form.kind}
          description={kind?.description}
          onValueChange={(value) => {
            const picked = choices.kinds.find((k) => k.kind === value);
            if (picked) setForm((f) => ({ ...f, kind: picked.kind, width: picked.width, height: picked.height }));
          }}
          options={choices.kinds.map((k) => ({ value: k.kind, label: k.label }))}
        />
      )}
      <InputField
        size="lg"
        orientation="vertical"
        name="title"
        label="Title"
        value={form.title}
        onChange={(event) => setForm((f) => ({ ...f, title: event.target.value }))}
      />
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-body-sm-medium text-primary">Projects</legend>
        <p className="text-body-xs-regular text-tertiary">
          None chosen: every project of whoever is looking. A project someone is not in counts nothing for them.
        </p>
        {choices.projects.length === 0 && (
          <p className="text-body-sm-regular text-secondary">You are not a member of any project yet.</p>
        )}
        {choices.projects.map((p) => (
          <CheckboxField
            key={p.id}
            size="md"
            label={`${p.name} (${p.identifier})`}
            checked={config.projects.includes(p.id)}
            onCheckedChange={(on) => setConfig({ projects: toggled(config.projects, p.id, on === true) })}
          />
        ))}
      </fieldset>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-body-sm-medium text-primary">States</legend>
        <p className="text-body-xs-regular text-tertiary">None chosen: every state.</p>
        <div className="flex flex-wrap gap-x-4 gap-y-2">
          {choices.state_groups.map((g) => (
            <CheckboxField
              key={g}
              size="md"
              label={GROUP_LABELS[g] ?? g}
              checked={config.state_groups.includes(g)}
              onCheckedChange={(on) => setConfig({ state_groups: toggled(config.state_groups, g, on === true) })}
            />
          ))}
        </div>
      </fieldset>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-body-sm-medium text-primary">Priorities</legend>
        <p className="text-body-xs-regular text-tertiary">None chosen: every priority.</p>
        <div className="flex flex-wrap gap-x-4 gap-y-2">
          {choices.priorities.map((p) => (
            <CheckboxField
              key={p}
              size="md"
              label={PRIORITY_LABELS[p] ?? p}
              checked={config.priorities.includes(p)}
              onCheckedChange={(on) => setConfig({ priorities: toggled(config.priorities, p, on === true) })}
            />
          ))}
        </div>
      </fieldset>
      <div className="flex flex-wrap gap-4">
        <SelectField<string>
          label="Created"
          width="fit"
          size="md"
          value={config.period}
          onValueChange={(value) => setConfig({ period: value ?? "all" })}
          options={choices.periods.map((p) => ({ value: p.id, label: p.label }))}
        />
        <SelectField<string>
          label="Assignee"
          width="fit"
          size="md"
          value={config.assignee}
          onValueChange={(value) => setConfig({ assignee: (value ?? "anyone") as TTeamosWidgetFilters["assignee"] })}
          options={choices.assignees.map((a) => ({ value: a.id, label: a.label }))}
        />
      </div>
      <CheckboxField
        size="md"
        label="Overdue only"
        description="Due before today, and not done or cancelled."
        checked={config.overdue}
        onCheckedChange={(on) => setConfig({ overdue: on === true })}
      />
      <div className="flex flex-wrap gap-4">
        <SelectField<string>
          label="Width"
          width="fit"
          size="md"
          value={String(form.width)}
          onValueChange={(value) => setForm((f) => ({ ...f, width: Number(value) }))}
          options={choices.widths.map((w) => ({ value: String(w), label: WIDTH_WORDS[w] ?? String(w) }))}
        />
        <SelectField<string>
          label="Height"
          width="fit"
          size="md"
          value={String(form.height)}
          onValueChange={(value) => setForm((f) => ({ ...f, height: Number(value) }))}
          options={choices.heights.map((h) => ({ value: String(h), label: heightWords(h) }))}
        />
      </div>
    </StructureDialog>
  );
}
