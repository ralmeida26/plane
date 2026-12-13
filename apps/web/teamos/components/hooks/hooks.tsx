/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * A project's inbound webhooks, in Plane's project settings ("Hooks", after Templates): the list, the hook's form
 * with its mapping, the secret shown once, and the confirmations for a new secret and a removal. The hook's own
 * page, with its delivery log, is hook.tsx.
 */

import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { Badge } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { setToast } from "@plane/blocks/toast";
import { copyTextToClipboard, renderFormattedDate, renderFormattedTime } from "@plane/utils";
import { PageError } from "@/teamos/components/page-error";
import { RowActions, StructureDialog, StructureTable, cell } from "@/teamos/components/structure/common";
import { toTeamosError } from "@/teamos/services/api.service";
import { TeamosHooksService } from "@/teamos/services/hooks.service";
import type {
  TTeamosDeliveryResult,
  TTeamosHook,
  TTeamosHookInput,
  TTeamosHookMode,
  TTeamosHookTarget,
  TTeamosHooks,
  TTeamosHookWithSecret,
} from "@/teamos/types";

export const hooksService = new TeamosHooksService();
export const hooksKey = (workspaceSlug: string, projectId: string) => `TEAMOS_HOOKS_${workspaceSlug}_${projectId}`;

/** The project's hooks and what their form offers, read once for the list and the hook's page. */
export function useHooks(workspaceSlug: string, projectId: string) {
  return useSWR(workspaceSlug && projectId ? hooksKey(workspaceSlug, projectId) : null, () =>
    hooksService.list(workspaceSlug, projectId)
  );
}

const DEFAULT = "default";

/** An example and a hint for each part a mapping fills. */
export const TARGET_HELP: Record<TTeamosHookTarget, { example: string; hint?: string }> = {
  name: { example: "{alert.title}", hint: "Cut to 255 characters." },
  description: { example: "{alert.message}", hint: "Plain text: a paragraph per blank line." },
  priority: { example: "{alert.severity}", hint: "Urgent, high, medium, low or none, in any case." },
  start_date: {
    example: "{alert.starts}",
    hint: "YYYY-MM-DD, or a date and time whose day in the workspace's time zone is taken. {$now}: when it came.",
  },
  target_date: {
    example: "{alert.due}",
    hint: "YYYY-MM-DD, or a date and time whose day in the workspace's time zone is taken. {$now}: when it came.",
  },
  assignees: {
    example: "{alert.owner}",
    hint: "Addresses of people who can be assigned in the project: one, a list, or several with commas.",
  },
  state: { example: "{alert.status}", hint: "The name of one of the project's states, in any case, such as Done." },
  external_id: {
    example: "{alert.id}",
    hint: "The sender's own id: a delivery with an id the hook made a work item for updates that work item.",
  },
};

export const RESULT_LABELS: Record<TTeamosDeliveryResult, string> = {
  created: "Created",
  updated: "Updated",
  refused: "Refused",
  ignored: "Ignored",
};

export const RESULT_BADGES: Record<TTeamosDeliveryResult, "success" | "info" | "danger"> = {
  created: "success",
  updated: "info",
  refused: "danger",
  ignored: "info",
};

export const when = (at: string) => `${renderFormattedDate(at)} ${renderFormattedTime(at)}`;

/** What a hook's template is, in words. */
export function templateWords(data: TTeamosHooks, hook: TTeamosHook): string {
  if (hook.template_removed) return "Removed: choose another";
  if (hook.template) return hook.template.name;
  const fallback = data.templates.find((t) => t.is_default);
  return fallback ? `The project's default (${fallback.name})` : "The project's default (none)";
}

/** The template a hook fills: its own, else the project's default. */
export function templateOf(data: TTeamosHooks, templateId: string) {
  return templateId === DEFAULT
    ? data.templates.find((t) => t.is_default)
    : data.templates.find((t) => t.id === templateId);
}

export async function copy(text: string, what: string) {
  try {
    await copyTextToClipboard(text);
    setToast({ type: "success", title: `Copied the ${what}` });
  } catch (failure) {
    setToast({ type: "error", title: "Not copied", message: toTeamosError(failure).message });
  }
}

// ---- the form ------------------------------------------------------------------------------------------
type TForm = {
  name: string;
  about: string;
  templateId: string;
  mapping: Partial<Record<TTeamosHookTarget, string>>;
  fields: Record<string, string>;
  paused: boolean;
  mode: TTeamosHookMode;
  matchKey: string;
};

const BLANK: TForm = {
  name: "",
  about: "",
  templateId: DEFAULT,
  mapping: {},
  fields: {},
  paused: false,
  mode: "upsert",
  matchKey: "",
};

/** What each mode does, in a sentence. */
export const MODE_HELP: Record<TTeamosHookMode, string> = {
  upsert: "Makes a work item, or updates the one made before for the same external id.",
  create: "Only makes work items: a record whose external id has one already is refused (a clock-in).",
  update:
    "Only updates the work item made before for the external id, by this hook or one with the same match key; a record with none is refused (a clock-out).",
};

function formOf(hook: TTeamosHook): TForm {
  const { fields, ...parts } = hook.mapping;
  return {
    name: hook.name,
    about: hook.about ?? "",
    templateId: hook.template?.id ?? DEFAULT,
    mapping: parts,
    fields: fields ?? {},
    paused: hook.paused,
    mode: hook.mode,
    matchKey: hook.match_key ?? "",
  };
}

/** The parts that are filled in, trimmed. */
const filled = (entries: [string, string | undefined][]) =>
  Object.fromEntries(entries.filter(([, value]) => value && value.trim()).map(([key, value]) => [key, value!.trim()]));

function inputOf(form: TForm, data: TTeamosHooks, isNew: boolean): TTeamosHookInput {
  const keys = new Set((templateOf(data, form.templateId)?.fields ?? []).map((field) => field.key));
  const fields = filled(Object.entries(form.fields).filter(([key]) => keys.has(key)));
  const input: TTeamosHookInput = {
    name: form.name.trim(),
    about: form.about.trim() || null,
    template_id: form.templateId === DEFAULT ? null : form.templateId,
    mapping: { ...filled(Object.entries(form.mapping)), ...(Object.keys(fields).length ? { fields } : {}) },
    mode: form.mode,
    match_key: form.matchKey.trim() || null,
  };
  if (!isNew) input.paused = form.paused;
  return input;
}

export function HookDialog({
  data,
  hook,
  onClose,
  save,
}: {
  data: TTeamosHooks;
  hook: TTeamosHook | "new" | null;
  onClose: () => void;
  save: (input: TTeamosHookInput) => Promise<void>;
}) {
  const [form, setForm] = useState<TForm>(BLANK);
  const [openedFor, setOpenedFor] = useState<TTeamosHook | "new" | null>(null);
  if (hook !== openedFor) {
    setOpenedFor(hook);
    setForm(hook && hook !== "new" ? formOf(hook) : BLANK);
  }
  const set = (change: Partial<TForm>) => setForm((current) => ({ ...current, ...change }));
  const isNew = hook === "new";
  const template = templateOf(data, form.templateId);

  return (
    <StructureDialog
      open={hook !== null}
      title={hook && hook !== "new" ? `Edit "${hook.name}"` : "New hook"}
      submitLabel={isNew ? "Add the hook" : "Save changes"}
      onClose={onClose}
      onSubmit={() => save(inputOf(form, data, isNew))}
    >
      <InputField
        size="lg"
        orientation="vertical"
        name="name"
        label="Name"
        placeholder="Monitoring"
        value={form.name}
        onChange={(event) => set({ name: event.target.value })}
      />
      <InputField
        size="lg"
        orientation="vertical"
        name="about"
        label="What it is for"
        placeholder="Alerts from the monitoring tool"
        value={form.about}
        onChange={(event) => set({ about: event.target.value })}
      />
      <SelectField<string>
        label="Template"
        size="md"
        hint="Its fields are filled from the delivery, and its defaults and rules apply, as in Plane's create form."
        value={form.templateId}
        onValueChange={(value) => set({ templateId: value ?? DEFAULT })}
        options={[
          { value: DEFAULT, label: "The project's default when a delivery comes" },
          ...data.templates.map((t) => ({ value: t.id, label: t.is_default ? `${t.name} (default)` : t.name })),
        ]}
      />
      <SelectField<string>
        label="What a record does"
        size="md"
        hint={MODE_HELP[form.mode]}
        value={form.mode}
        onValueChange={(value) => set({ mode: (value as TTeamosHookMode) ?? "upsert" })}
        options={data.modes.map((mode) => ({ value: mode.key, label: mode.label }))}
      />
      <InputField
        size="md"
        orientation="vertical"
        name="match_key"
        label="Match key"
        placeholder="timeclock"
        hint="Optional. Hooks of the project with the same match key find each other's work items by external id, so one hook makes a work item and another finishes it."
        value={form.matchKey}
        onChange={(event) => set({ matchKey: event.target.value })}
      />
      <fieldset className="flex flex-col gap-3">
        <legend className="text-body-sm-medium text-primary">Where each part is in the sender's JSON</legend>
        <p className="text-body-xs-regular text-tertiary">
          Name a field of the sender's JSON in braces, by its path: {"{alert.title}"}, or {"{alert.tags.0}"} for the
          first of a list. Text around it is kept: "Disk full on {"{alert.host}"}". A part left empty, or empty in a
          delivery, keeps the template's. {"{$now}"} is when the record came.
        </p>
        {data.targets.map((target) => (
          <InputField
            key={target.key}
            size="md"
            orientation="vertical"
            name={`mapping-${target.key}`}
            label={target.label}
            placeholder={TARGET_HELP[target.key].example}
            description={TARGET_HELP[target.key].hint}
            value={form.mapping[target.key] ?? ""}
            onChange={(event) => set({ mapping: { ...form.mapping, [target.key]: event.target.value } })}
          />
        ))}
      </fieldset>
      <fieldset className="flex flex-col gap-3">
        <legend className="text-body-sm-medium text-primary">
          {template ? `The fields of "${template.name}"` : "Fields"}
        </legend>
        {!template && (
          <p className="text-body-xs-regular text-tertiary">
            The project has no default template: the work item gets no fields.
          </p>
        )}
        {template && template.fields.length === 0 && (
          <p className="text-body-xs-regular text-tertiary">The template has no fields.</p>
        )}
        {template?.fields.map((field) => (
          <InputField
            key={field.key}
            size="md"
            orientation="vertical"
            name={`field-${field.key}`}
            label={`${field.label}${field.required ? " (required)" : ""}`}
            placeholder={`{${field.key}}`}
            value={form.fields[field.key] ?? ""}
            onChange={(event) => set({ fields: { ...form.fields, [field.key]: event.target.value } })}
          />
        ))}
        {form.mode === "update" && !form.mapping.external_id?.trim() && (
          <p className="text-body-xs-regular text-tertiary">
            Map the external id: a hook that only updates finds its work item by it.
          </p>
        )}
        {template && form.mode !== "update" && !form.mapping.name?.trim() && (
          <p className="text-body-xs-regular text-tertiary">
            {template.title
              ? `With no name mapped, the template's title names the work item: ${template.title}`
              : "Map the name: the template has no title to use instead."}
          </p>
        )}
      </fieldset>
      {!isNew && (
        <CheckboxField
          size="md"
          label="Paused"
          description="Deliveries are refused, with the reason, until it is turned back on."
          checked={form.paused}
          onCheckedChange={(checked) => set({ paused: checked })}
        />
      )}
    </StructureDialog>
  );
}

// ---- the secret, shown once ------------------------------------------------------------------------------
export function SecretDialog({ shown, onClose }: { shown: TTeamosHookWithSecret | null; onClose: () => void }) {
  const example = shown
    ? `curl -X POST ${shown.hook.url} \\\n  -H "Authorization: Bearer $TEAMOS_HOOK_SECRET" \\\n  -H "Content-Type: application/json" \\\n  -d '{"alert": {"title": "Disk full"}}'`
    : "";
  return (
    <Dialog
      open={shown !== null}
      onOpenChange={(isOpen) => {
        if (!isOpen) onClose();
      }}
    >
      <DialogContent size="md">
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>{shown ? `The secret of "${shown.hook.name}"` : "The secret"}</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogBody tabIndex={0}>
            {shown && (
              <div className="flex flex-col gap-4">
                <p className="text-body-sm-regular text-secondary">
                  Copy it now and give it to the system that sends: it is not shown again. TeamOS keeps only a hash of
                  it, and its last four characters (…{shown.hook.secret_hint}) to tell it apart.
                </p>
                <div className="flex items-end gap-2">
                  <InputField
                    size="md"
                    orientation="vertical"
                    name="secret"
                    label="Secret"
                    readOnly
                    value={shown.secret}
                  />
                  <Button
                    variant="secondary"
                    size="md"
                    stretch="auto"
                    label="Copy"
                    aria-label="Copy the secret"
                    onClick={() => void copy(shown.secret, "secret")}
                  />
                </div>
                <div className="flex items-end gap-2">
                  <InputField
                    size="md"
                    orientation="vertical"
                    name="url"
                    label="Address"
                    readOnly
                    value={shown.hook.url}
                  />
                  <Button
                    variant="secondary"
                    size="md"
                    stretch="auto"
                    label="Copy"
                    aria-label="Copy the address"
                    onClick={() => void copy(shown.hook.url, "address")}
                  />
                </div>
                <div className="flex flex-col gap-1">
                  <p className="text-body-sm-medium text-primary">A delivery</p>
                  <p className="text-body-xs-regular text-tertiary">
                    A POST of a JSON object, with the secret in the Authorization header (or in X-TeamOS-Secret), never
                    in the address.
                  </p>
                  <pre className="overflow-x-auto rounded-md bg-layer-1 p-3 text-body-xs-regular text-primary">
                    {example}
                  </pre>
                </div>
              </div>
            )}
          </DialogBody>
        </DialogMain>
        <DialogActions>
          <Button variant="primary" size="md" stretch="auto" label="Done" onClick={onClose} />
        </DialogActions>
      </DialogContent>
    </Dialog>
  );
}

// ---- the changes of a hook, shared by the list and the hook's page -----------------------------------------------
type TAsk = { kind: "secret" | "remove"; hook: TTeamosHook } | null;

/** Edit, pause or turn on, a new secret and removal, with their dialogs; the list and the hook's page use it. */
export function useHookActions(
  workspaceSlug: string,
  projectId: string,
  data: TTeamosHooks | undefined,
  refresh: () => Promise<unknown>,
  onRemoved?: () => void
) {
  const [editing, setEditing] = useState<TTeamosHook | "new" | null>(null);
  const [asking, setAsking] = useState<TAsk>(null);
  const [shown, setShown] = useState<TTeamosHookWithSecret | null>(null);

  const save = async (input: TTeamosHookInput) => {
    if (editing === "new") {
      const added = await hooksService.add(workspaceSlug, projectId, input);
      setToast({ type: "success", title: `Added "${added.hook.name}"` });
      setShown(added);
    } else if (editing) {
      const saved = await hooksService.change(workspaceSlug, projectId, editing.id, input);
      setToast({ type: "success", title: `Saved "${saved.hook.name}"` });
    }
    await refresh();
  };

  const pause = async (hook: TTeamosHook) => {
    try {
      await hooksService.change(workspaceSlug, projectId, hook.id, { paused: !hook.paused });
      setToast({ type: "success", title: hook.paused ? `Turned "${hook.name}" back on` : `Paused "${hook.name}"` });
    } catch (failure) {
      setToast({ type: "error", title: "Not saved", message: toTeamosError(failure).message });
    }
    await refresh();
  };

  const confirm = async () => {
    if (!asking) return;
    if (asking.kind === "secret") {
      setShown(await hooksService.newSecret(workspaceSlug, projectId, asking.hook.id));
    } else {
      const answer = await hooksService.remove(workspaceSlug, projectId, asking.hook.id);
      setToast({ type: "success", title: answer.message });
      onRemoved?.();
    }
    await refresh();
  };

  const dialogs = data ? (
    <>
      <HookDialog data={data} hook={editing} onClose={() => setEditing(null)} save={save} />
      <StructureDialog
        open={asking !== null}
        title={
          asking?.kind === "secret"
            ? `Make a new secret for "${asking.hook.name}"?`
            : `Remove the hook "${asking?.hook.name ?? ""}"?`
        }
        submitLabel={asking?.kind === "secret" ? "Make a new secret" : "Remove"}
        danger
        onClose={() => setAsking(null)}
        onSubmit={confirm}
      >
        <p className="text-body-sm-regular text-secondary">
          {asking?.kind === "secret"
            ? `The secret ending in …${asking.hook.secret_hint} stops working at once: deliveries with it are refused until the sender has the new one.`
            : "Its address stops taking deliveries at once, and its delivery log goes with it. The work items it made stay."}
        </p>
      </StructureDialog>
      <SecretDialog shown={shown} onClose={() => setShown(null)} />
    </>
  ) : null;

  return {
    dialogs,
    add: () => setEditing("new"),
    edit: (hook: TTeamosHook) => setEditing(hook),
    pause,
    newSecret: (hook: TTeamosHook) => setAsking({ kind: "secret", hook }),
    remove: (hook: TTeamosHook) => setAsking({ kind: "remove", hook }),
  };
}

// ---- the list -------------------------------------------------------------------------------------------
export function TeamosProjectHooks({ workspaceSlug, projectId }: { workspaceSlug: string; projectId: string }) {
  const { data, error, mutate } = useHooks(workspaceSlug, projectId);
  const actions = useHookActions(workspaceSlug, projectId, data, () => mutate());

  if (error) return <PageError error={error} />;
  if (!data) return <p className="text-body-sm-regular text-tertiary">Loading the hooks…</p>;
  const base = `/${workspaceSlug}/settings/projects/${projectId}/hooks`;

  return (
    <section aria-labelledby="teamos-hooks" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex max-w-3xl flex-col gap-1">
          <h2 id="teamos-hooks" className="text-body-md-medium text-primary">
            Hooks
          </h2>
          <p className="text-body-sm-regular text-secondary">
            Inbound webhooks of the {data.project.name} project ({data.project.identifier}): another system posts its
            own JSON to a hook's address, with the hook's secret, and a work item is made from it, or updated when the
            same id comes again. A hook can also pull its records from a source itself, such as a Notion database, and
            hooks that share a match key work on the same work items (a clock-in and its clock-out). The System user
            makes them, with the template's rules. Each hook's page has its source and its delivery log.
          </p>
        </div>
        <Button variant="primary" size="sm" stretch="auto" label="Add a hook" onClick={actions.add} />
      </div>
      <StructureTable head={["Hook", "Template", "Secret", "Last delivery", ""]} empty="No hooks yet.">
        {data.hooks.map((hook) => (
          <tr key={hook.id}>
            <td className={cell}>
              <div className="flex flex-col gap-1">
                <span className="flex items-center gap-2">
                  <Link href={`${base}/${hook.id}/`} className="text-accent-primary hover:underline">
                    {hook.name}
                  </Link>
                  {hook.paused && <Badge variant="warning" size="sm" label="Paused" />}
                </span>
                {hook.about && <span className="text-body-xs-regular text-tertiary">{hook.about}</span>}
                {(hook.mode !== "upsert" ||
                  hook.match_key ||
                  hook.adapter !== "json" ||
                  "every_minutes" in hook.pull) && (
                  <span className="flex flex-wrap gap-1">
                    {hook.mode !== "upsert" && (
                      <Badge
                        variant="neutral"
                        size="sm"
                        label={hook.mode === "create" ? "Only makes" : "Only updates"}
                      />
                    )}
                    {hook.match_key && <Badge variant="neutral" size="sm" label={`Match: ${hook.match_key}`} />}
                    {hook.adapter === "notion" && <Badge variant="neutral" size="sm" label="Notion" />}
                    {"every_minutes" in hook.pull && <Badge variant="neutral" size="sm" label="Pulls" />}
                    {hook.pending_verification_token && <Badge variant="warning" size="sm" label="Verify in Notion" />}
                  </span>
                )}
              </div>
            </td>
            <td className={`${cell} ${hook.template_removed ? "text-danger-primary" : ""}`}>
              {templateWords(data, hook)}
            </td>
            <td className={cell}>
              …{hook.secret_hint} · {renderFormattedDate(hook.secret_made_at)}
            </td>
            <td className={cell}>
              {hook.last_delivery ? (
                <span className="flex items-center gap-2">
                  <Badge
                    variant={RESULT_BADGES[hook.last_delivery.result]}
                    size="sm"
                    label={RESULT_LABELS[hook.last_delivery.result]}
                  />
                  {when(hook.last_delivery.created_at)}
                </span>
              ) : (
                "None yet"
              )}
            </td>
            <td className={cell}>
              <RowActions>
                <Button
                  variant="ghost"
                  size="sm"
                  stretch="auto"
                  label="Edit"
                  aria-label={`Edit the hook ${hook.name}`}
                  onClick={() => actions.edit(hook)}
                />
                <Button
                  variant="ghost"
                  size="sm"
                  stretch="auto"
                  label={hook.paused ? "Turn on" : "Pause"}
                  aria-label={`${hook.paused ? "Turn on" : "Pause"} the hook ${hook.name}`}
                  onClick={() => void actions.pause(hook)}
                />
                <Button
                  variant="ghost"
                  size="sm"
                  stretch="auto"
                  label="New secret"
                  aria-label={`Make a new secret for the hook ${hook.name}`}
                  onClick={() => actions.newSecret(hook)}
                />
                <Button
                  variant="ghost"
                  size="sm"
                  stretch="auto"
                  label="Remove"
                  aria-label={`Remove the hook ${hook.name}`}
                  onClick={() => actions.remove(hook)}
                />
              </RowActions>
            </td>
          </tr>
        ))}
      </StructureTable>
      {actions.dialogs}
    </section>
  );
}
