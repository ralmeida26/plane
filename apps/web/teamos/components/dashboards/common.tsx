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
import { GROUP_LABELS, PRIORITY_LABELS, plural } from "@/teamos/components/format";
import { dashboardsService } from "@/teamos/services/dashboards.service";
import type {
  TTeamosDashboard,
  TTeamosDashboardChoices,
  TTeamosDashboardInput,
  TTeamosSharing,
  TTeamosWidget,
  TTeamosWidgetConfig,
  TTeamosWidgetFilters,
  TTeamosWidgetInput,
  TTeamosWidgetKind,
  TTeamosMeasure,
} from "@/teamos/types";
import { BarView, CountView, LeaderboardView, LineView, ListView, MEASURE_WORDS, TableView } from "./widget-views";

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
  state_groups: [],
  priorities: [],
  period: "all",
  assignee: "anyone",
  overdue: false,
};

/** What the period counts, by the widget's measure (widgets.MEASURES) or its table's columns. */
function periodNote(kind: TTeamosWidgetKind | undefined, config: TTeamosWidgetConfig): string {
  if (kind?.kind === "line")
    return String(config.series).endsWith("_time")
      ? "The chart runs over this period: the time in progress in each day, week or month."
      : "The chart runs over this period.";
  if (kind?.kind === "table" && config.columns === "measures")
    return "Work items completed in it, and time in progress during it.";
  if (kind?.kind === "table" && config.columns === "compare")
    return config.time === "field_average" ? "Work items that end in it." : "Work items completed in it.";
  if (kind?.kind === "table" && config.columns === "fields") return "Work items that end in it.";
  const measure = config.measure as TTeamosMeasure | undefined;
  if (measure === "field_average" || measure === "field_total") return "Work items that end in it.";
  if (measure === "completed" || measure === "average_time") return "Work items completed in it.";
  if (measure === "total_time") return "Time in progress during it.";
  return "Work items created in it.";
}

/** Whether these settings count the time between a start and an end field (widgets.needs_fields). */
const needsFields = (config: TTeamosWidgetConfig) =>
  config.measure === "field_average" ||
  config.measure === "field_total" ||
  config.columns === "fields" ||
  (config.columns === "compare" && config.time === "field_average");

/** An option shown only with some settings: a table's Time, only for each assignee against the team. */
const optionShown = (key: string, config: TTeamosWidgetConfig) => key !== "time" || config.columns === "compare";

/** A kind's options at their defaults. */
const defaultsOf = (kind: TTeamosWidgetKind | undefined): Record<string, unknown> =>
  Object.fromEntries((kind?.options ?? []).map((option) => [option.key, option.default]));

const toggled = (list: string[], item: string, on: boolean) =>
  on ? [...list.filter((x) => x !== item), item] : list.filter((x) => x !== item);

/** What a widget counts, in words: "Todo, In progress · High · Last 30 days". Its project is the dashboard's. */
export function describeFilters(config: TTeamosWidgetFilters, choices: TTeamosDashboardChoices): string {
  const parts: string[] = [];
  const measure = (config as TTeamosWidgetConfig).measure as TTeamosMeasure | undefined;
  if (measure && measure !== "items") parts.push(MEASURE_WORDS[measure] ?? measure);
  if (config.state_groups.length) parts.push(config.state_groups.map((g) => GROUP_LABELS[g] ?? g).join(", "));
  if (config.priorities.length) parts.push(config.priorities.map((p) => PRIORITY_LABELS[p] ?? p).join(", "));
  if (config.period !== "all") parts.push(choices.periods.find((p) => p.id === config.period)?.label ?? config.period);
  if (config.assignee === "me") parts.push("Assigned to you");
  if (config.assignee === "nobody") parts.push("Assigned to nobody");
  if (config.overdue) parts.push("Overdue");
  return parts.join(" · ") || "Every work item";
}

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
        <div className="flex min-h-0 flex-1 flex-col gap-1">
          {data.kind === "count" && <CountView title={widget.title} data={data} />}
          {data.kind === "bar" && <BarView title={widget.title} data={data} />}
          {data.kind === "line" && <LineView title={widget.title} data={data} />}
          {data.kind === "table" && <TableView title={widget.title} data={data} workspaceSlug={workspaceSlug} />}
          {data.kind === "list" && <ListView title={widget.title} data={data} workspaceSlug={workspaceSlug} />}
          {data.kind === "leaderboard" && <LeaderboardView title={widget.title} data={data} />}
          {data.note && <p className="text-body-xs-regular text-secondary">{data.note}</p>}
          {!data.note && data.hidden_projects > 0 && (
            <p className="text-body-xs-regular text-secondary">
              The dashboard's project is not one of yours, so its work items are not counted here.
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

/** Where a new dashboard may start: empty ("empty"), a template ("template:<id>") or a copy ("copy:<id>"), with
 * the name it suggests. */
export type TDashboardStart = { id: string; label: string; description?: string; name?: string; project?: string };

/** The Project choice that means every project of whoever is looking. */
const ALL_PROJECTS = "all";

/** The start's part of a new dashboard's POST. */
const startInput = (start: string): TTeamosDashboardInput =>
  start.startsWith("template:")
    ? { template: start.slice("template:".length) }
    : start.startsWith("copy:")
      ? { copy_of: start.slice("copy:".length) }
      : {};

/** "New dashboard", "Make a copy" and "Edit the dashboard": its project first, where a new one starts, its name,
 * what it is for, and who sees it. */
export function DashboardDialog({
  open,
  dashboard,
  choices,
  starts = [],
  start: firstStart = "empty",
  onClose,
  save,
}: {
  open: boolean;
  dashboard: TTeamosDashboard | null;
  choices: TTeamosDashboardChoices;
  starts?: TDashboardStart[];
  start?: string;
  onClose: () => void;
  save: (input: TTeamosDashboardInput) => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [sharing, setSharing] = useState<TTeamosSharing>("private");
  const [project, setProject] = useState(ALL_PROJECTS);
  const [start, setStart] = useState("empty");
  useEffect(() => {
    if (!open) return;
    setName(dashboard?.name ?? starts.find((s) => s.id === firstStart)?.name ?? "");
    setDescription(dashboard?.description ?? "");
    setSharing(dashboard?.sharing ?? "private");
    setProject(
      dashboard ? (dashboard.project?.id ?? ALL_PROJECTS) : projectOf(starts.find((s) => s.id === firstStart))
    );
    setStart(firstStart);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the starts are read when the dialog opens
  }, [open, dashboard, firstStart]);
  const owns = !dashboard || dashboard.mine;
  const projectOptions = [
    { value: ALL_PROJECTS, label: "All your projects" },
    ...choices.projects.map((p) => ({ value: p.id, label: `${p.name} (${p.identifier})` })),
    // A dashboard's project the person is not in (an admin keeping a shared one) stays a choice.
    ...(dashboard?.project && !choices.projects.some((p) => p.id === dashboard.project?.id)
      ? [{ value: dashboard.project.id, label: `${dashboard.project.name} (${dashboard.project.identifier})` }]
      : []),
  ];
  const projectOf = (s: TDashboardStart | undefined) =>
    s?.project && choices.projects.some((p) => p.id === s.project) ? s.project : ALL_PROJECTS;
  const picked = starts.find((s) => s.id === start);
  const pick = (value: string) => {
    const before = starts.find((s) => s.id === start);
    const next = starts.find((s) => s.id === value);
    // A name the person typed stays; one the last start suggested follows the new one.
    if (!name.trim() || name === before?.name) setName(next?.name ?? "");
    // A copy counts the project of the dashboard it copies, when it is one of the person's.
    if (project === projectOf(before)) setProject(projectOf(next));
    setStart(value);
  };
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
          ...(!dashboard || project !== (dashboard.project?.id ?? ALL_PROJECTS)
            ? { project: project === ALL_PROJECTS ? null : project }
            : {}),
          ...(dashboard ? {} : startInput(start)),
        })
      }
    >
      <SelectField<string>
        label="Project"
        width="fit"
        size="md"
        value={project}
        description={
          project === ALL_PROJECTS
            ? "Every widget counts the projects of whoever is looking."
            : "Every widget counts this project. Someone who is not in it sees nothing counted."
        }
        onValueChange={(value) => setProject(value ?? ALL_PROJECTS)}
        options={projectOptions}
      />
      {!dashboard && starts.length > 1 && (
        <SelectField<string>
          label="Start from"
          width="fit"
          size="md"
          value={start}
          description={picked?.description}
          onValueChange={(value) => pick(value ?? "empty")}
          options={starts.map((s) => ({ value: s.id, label: s.label }))}
        />
      )}
      {!dashboard && starts.length === 1 && picked?.description && (
        <p className="text-body-sm-regular text-secondary">{picked.description}</p>
      )}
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

type TWidgetForm = { kind: string; title: string; width: number; height: number; config: TTeamosWidgetConfig };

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
    config: Object.assign({}, BLANK_FILTERS, defaultsOf(first)),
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
            config: Object.assign({}, BLANK_FILTERS, defaultsOf(first)),
          }
    );
  }, [open, widget, first]);
  const config = form.config;
  const setConfig = (change: Partial<TTeamosWidgetConfig>) =>
    setForm((f) => ({ ...f, config: { ...f.config, ...change } }));
  const kind = choices.kinds.find((k) => k.kind === form.kind);
  const labels = (config.labels ?? {}) as Record<string, string>;
  // The figures its settings show now: a table's columns by state, or its measures; a chart's lines.
  const shownFigures = (kind?.figures ?? []).filter(
    (f) =>
      !f.when ||
      String(config[f.when.key] ?? kind?.options.find((o) => o.key === f.when?.key)?.default) === String(f.when.value)
  );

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
            if (picked)
              setForm((f) => ({
                ...f,
                kind: picked.kind,
                width: picked.width,
                height: picked.height,
                config: Object.assign({}, f.config, defaultsOf(picked)),
              }));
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
      {(kind?.options ?? [])
        .filter((option) => optionShown(option.key, config))
        .map((option) =>
          typeof option.default === "boolean" ? (
            <CheckboxField
              key={option.key}
              size="md"
              label={option.label}
              description={option.hint || undefined}
              checked={config[option.key] === true}
              onCheckedChange={(on) => setConfig({ [option.key]: on === true })}
            />
          ) : (
            <SelectField<string>
              key={option.key}
              label={option.label}
              width="fit"
              size="md"
              description={option.hint || undefined}
              value={String(config[option.key] ?? option.default)}
              onValueChange={(value) =>
                setConfig({ [option.key]: option.choices.find((c) => String(c.id) === value)?.id ?? option.default })
              }
              options={option.choices.map((c) => ({ value: String(c.id), label: c.label }))}
            />
          )
        )}
      {kind?.fields && needsFields(config) && (
        <div className="flex flex-wrap gap-4">
          {(
            [
              ["start_field", "Start field", "When each work item starts."],
              ["end_field", "End field", "When it ends: a work item counts in the period it ends in."],
            ] as const
          ).map(([key, label, hint]) => (
            <SelectField<string>
              key={key}
              label={label}
              width="fit"
              size="md"
              placeholder="Choose a Date and time field"
              description={
                choices.datetime_fields.length
                  ? hint
                  : "This workspace has no Date and time field yet: add one to a work item template."
              }
              value={typeof config[key] === "string" ? (config[key] as string) : undefined}
              onValueChange={(value) => setConfig({ [key]: value ?? null })}
              options={choices.datetime_fields.map((f) => ({ value: f.key, label: f.label }))}
            />
          ))}
        </div>
      )}
      {shownFigures.length > 0 && (
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-body-sm-medium text-primary">Labels</legend>
          <p className="text-body-xs-regular text-tertiary">
            What its readers see for each figure, in your own words. Left empty, a figure keeps its usual name.
          </p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {shownFigures.map((f) => (
              <InputField
                key={f.id}
                size="md"
                orientation="vertical"
                name={`label-${f.id}`}
                label={f.label}
                placeholder={f.label}
                maxLength={40}
                value={labels[f.id] ?? ""}
                onChange={(event) => setConfig({ labels: { ...labels, [f.id]: event.target.value } })}
              />
            ))}
          </div>
        </fieldset>
      )}
      {kind?.filters !== false && (
        <>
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
              label="Period"
              width="fit"
              size="md"
              description={periodNote(kind, config)}
              value={config.period}
              onValueChange={(value) => setConfig({ period: value ?? "all" })}
              options={choices.periods.map((p) => ({ value: p.id, label: p.label }))}
            />
            <SelectField<string>
              label="Assignee"
              width="fit"
              size="md"
              value={config.assignee}
              onValueChange={(value) =>
                setConfig({ assignee: (value ?? "anyone") as TTeamosWidgetFilters["assignee"] })
              }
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
        </>
      )}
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
