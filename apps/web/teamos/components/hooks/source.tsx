/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * A hook's source, on the hook's page: how it reads what comes (JSON or Notion), how a sender proves itself (the
 * secret or a signature), the credentials it fetches with, and what it pulls on a schedule, with "Pull now" and
 * Notion's verification token. The settings are apps/api/plane/teamos/intake_sources.py's; keys and credentials
 * are write-only: the page says whether they are set, never what they are.
 */

import { useState } from "react";
import { useSWRConfig } from "swr";
import { Badge } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { TextAreaField } from "@makeplane/propel/components/text-area-field";
import { setToast } from "@plane/blocks/toast";
import { StructureDialog } from "@/teamos/components/structure/common";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosHook, TTeamosHookAdapter, TTeamosHookInput, TTeamosHookPull, TTeamosHooks } from "@/teamos/types";
import { MODE_HELP, copy, hooksService, when } from "./hooks";

type TJsonPull = Extract<TTeamosHookPull, { url: string }>;
type TNotionPull = Extract<TTeamosHookPull, { database_id: string }>;

const isNotionPull = (pull: TTeamosHook["pull"]): pull is TNotionPull => "database_id" in pull;
const isJsonPull = (pull: TTeamosHook["pull"]): pull is TJsonPull => "url" in pull;

// ---- the form ------------------------------------------------------------------------------------------------
type TForm = {
  adapter: TTeamosHookAdapter;
  recordsPath: string;
  signed: boolean;
  sigHeader: string;
  sigPrefix: string;
  sigEncoding: "hex" | "base64";
  /** A new signing key; empty keeps the one it has. */
  signingKey: string;
  removeSigningKey: boolean;
  /** New credentials; empty keeps the ones it has. */
  token: string;
  credHeader: string;
  credValue: string;
  removeCredentials: boolean;
  pulls: boolean;
  pullEnabled: boolean;
  every: string;
  databaseId: string;
  url: string;
  method: "GET" | "POST";
  body: string;
  pullRecordsPath: string;
  cursorPath: string;
  cursorParam: string;
};

function formOf(hook: TTeamosHook): TForm {
  const pull = hook.pull;
  const json = isJsonPull(pull) ? pull : null;
  const sig = "header" in hook.signature ? hook.signature : null;
  return {
    adapter: hook.adapter,
    recordsPath: hook.records_path ?? "",
    signed: hook.adapter === "json" && sig !== null,
    sigHeader: sig?.header ?? "X-Hub-Signature-256",
    sigPrefix: sig?.prefix ?? "sha256=",
    sigEncoding: sig?.encoding ?? "hex",
    signingKey: "",
    removeSigningKey: false,
    token: "",
    credHeader: "Authorization",
    credValue: "",
    removeCredentials: false,
    pulls: Object.keys(pull).length > 0,
    pullEnabled: "enabled" in pull ? pull.enabled : true,
    every: String("every_minutes" in pull ? pull.every_minutes : 15),
    databaseId: isNotionPull(pull) ? pull.database_id : "",
    url: json?.url ?? "",
    method: json?.method ?? "GET",
    body: json?.body ? JSON.stringify(json.body, null, 2) : "",
    pullRecordsPath: json?.records_path ?? "",
    cursorPath: json?.cursor_path ?? "",
    cursorParam: json?.cursor_param ?? "",
  };
}

/** What the form sends: only what it changes of the keys and credentials, which are never read back. */
function inputOf(form: TForm, hook: TTeamosHook): TTeamosHookInput {
  const notion = form.adapter === "notion";
  const input: TTeamosHookInput = {
    adapter: form.adapter,
    records_path: notion ? null : form.recordsPath.trim() || null,
  };
  if (!notion) {
    input.signature = form.signed
      ? { header: form.sigHeader.trim(), prefix: form.sigPrefix, encoding: form.sigEncoding }
      : {};
  }
  if (form.removeSigningKey) input.signing_key = null;
  else if (!notion && form.signed && form.signingKey.trim()) input.signing_key = form.signingKey.trim();

  if (form.removeCredentials) input.credentials = null;
  else if (notion && form.token.trim()) input.credentials = { token: form.token.trim() };
  else if (!notion && form.credValue.trim())
    input.credentials = { header: form.credHeader.trim() || "Authorization", value: form.credValue.trim() };
  else if (form.adapter !== hook.adapter && hook.has_credentials)
    throw new Error("The hook reads another kind of source now: enter its credentials again, or remove them.");

  if (!form.pulls) {
    input.pull = {};
  } else {
    const every = Number(form.every);
    if (notion) {
      input.pull = { database_id: form.databaseId.trim(), every_minutes: every, enabled: form.pullEnabled };
    } else {
      let body: Record<string, unknown> | null = null;
      if (form.method === "POST" && form.body.trim()) {
        try {
          body = JSON.parse(form.body) as Record<string, unknown>;
        } catch {
          throw new Error("Pull: the body is not JSON. Write it as a JSON object, or leave it empty.");
        }
      }
      input.pull = {
        url: form.url.trim(),
        method: form.method,
        body,
        records_path: form.pullRecordsPath.trim() || null,
        cursor_path: form.cursorPath.trim() || null,
        cursor_param: form.cursorParam.trim() || null,
        every_minutes: every,
        enabled: form.pullEnabled,
      };
    }
  }
  return input;
}

function SetOrNot({ set, what }: { set: boolean; what: string }) {
  return set ? (
    <Badge variant="success" size="sm" label={`${what} set`} />
  ) : (
    <Badge variant="neutral" size="sm" label={`No ${what.toLowerCase()}`} />
  );
}

export function SourceDialog({
  data,
  hook,
  open,
  onClose,
  save,
}: {
  data: TTeamosHooks;
  hook: TTeamosHook;
  open: boolean;
  onClose: () => void;
  save: (input: TTeamosHookInput) => Promise<void>;
}) {
  const [form, setForm] = useState<TForm>(() => formOf(hook));
  const [wasOpen, setWasOpen] = useState(open);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (open) setForm(formOf(hook));
  }
  const set = (change: Partial<TForm>) => setForm((current) => ({ ...current, ...change }));
  const notion = form.adapter === "notion";
  const [least, most] = data.limits.pull_every_minutes;

  return (
    <StructureDialog
      open={open}
      title={`The source of "${hook.name}"`}
      submitLabel="Save the source"
      onClose={onClose}
      onSubmit={() => save(inputOf(form, hook))}
    >
      <SelectField<string>
        label="It reads"
        size="md"
        hint={
          notion
            ? "Notion pages, made plain: map a property as {props.<its name>}, such as {props.Employee} or {props.Shift.start}; the page's own id is {id}."
            : "The JSON as the sender sends it, or as the source answers."
        }
        value={form.adapter}
        onValueChange={(value) => set({ adapter: (value as TTeamosHookAdapter) ?? "json" })}
        options={data.adapters.map((adapter) => ({ value: adapter.key, label: adapter.label }))}
      />

      {!notion && (
        <InputField
          size="md"
          orientation="vertical"
          name="records_path"
          label="Records in a delivery"
          placeholder="results"
          hint={`Optional: the path to a list in the body, each item one work item (up to ${data.limits.max_records}). Empty: the whole body is one record.`}
          value={form.recordsPath}
          onChange={(event) => set({ recordsPath: event.target.value })}
        />
      )}

      <fieldset className="flex flex-col gap-3">
        <legend className="text-body-sm-medium text-primary">How a sender proves itself</legend>
        {notion ? (
          <p className="text-body-xs-regular text-tertiary">
            Notion signs what it sends (X-Notion-Signature) with the token it sends when the subscription is made: the
            hook keeps that token as its signing key, and shows it once on this page for you to paste into Notion.
          </p>
        ) : (
          <CheckboxField
            size="md"
            label="It signs the body"
            description="Instead of sending the hook's secret, the sender signs the body with HMAC-SHA256 (GitHub, Shopify and the like)."
            checked={form.signed}
            onCheckedChange={(checked) => set({ signed: checked })}
          />
        )}
        {!notion && form.signed && (
          <>
            <InputField
              size="md"
              orientation="vertical"
              name="sig_header"
              label="Signature header"
              placeholder="X-Hub-Signature-256"
              value={form.sigHeader}
              onChange={(event) => set({ sigHeader: event.target.value })}
            />
            <div className="grid grid-cols-2 gap-3">
              <InputField
                size="md"
                orientation="vertical"
                name="sig_prefix"
                label="Before the signature"
                placeholder="sha256="
                value={form.sigPrefix}
                onChange={(event) => set({ sigPrefix: event.target.value })}
              />
              <SelectField<string>
                label="Written as"
                size="md"
                value={form.sigEncoding}
                onValueChange={(value) => set({ sigEncoding: value === "base64" ? "base64" : "hex" })}
                options={[
                  { value: "hex", label: "Hex" },
                  { value: "base64", label: "Base64" },
                ]}
              />
            </div>
            <InputField
              size="md"
              orientation="vertical"
              type="password"
              autoComplete="off"
              name="signing_key"
              label="Signing key"
              placeholder={hook.has_signing_key ? "Set: type a new one to replace it" : "The key the sender signs with"}
              hint="Kept encrypted and never shown again."
              value={form.signingKey}
              disabled={form.removeSigningKey}
              onChange={(event) => set({ signingKey: event.target.value })}
            />
          </>
        )}
        {hook.has_signing_key && (
          <CheckboxField
            size="md"
            label="Remove the signing key"
            description={
              notion
                ? "Do this to subscribe Notion again: the hook then takes Notion's next verification request."
                : "Signed deliveries are refused until a new key is set."
            }
            checked={form.removeSigningKey}
            onCheckedChange={(checked) => set({ removeSigningKey: checked })}
          />
        )}
      </fieldset>

      <fieldset className="flex flex-col gap-3">
        <legend className="text-body-sm-medium text-primary">What the hook fetches with</legend>
        <p className="text-body-xs-regular text-tertiary">
          {notion
            ? "The Notion integration's token. Needed to pull, and for Notion's events, which name a page but do not carry it. Share the database with the integration in Notion."
            : "Needed only to pull: the header the source's API wants."}{" "}
          Kept encrypted and never shown again.
        </p>
        {notion ? (
          <InputField
            size="md"
            orientation="vertical"
            type="password"
            autoComplete="off"
            name="token"
            label="Integration token"
            placeholder={hook.has_credentials ? "Set: type a new one to replace it" : "ntn_…"}
            value={form.token}
            disabled={form.removeCredentials}
            onChange={(event) => set({ token: event.target.value })}
          />
        ) : (
          <div className="grid grid-cols-[1fr_2fr] gap-3">
            <InputField
              size="md"
              orientation="vertical"
              name="cred_header"
              label="Header"
              placeholder="Authorization"
              value={form.credHeader}
              disabled={form.removeCredentials}
              onChange={(event) => set({ credHeader: event.target.value })}
            />
            <InputField
              size="md"
              orientation="vertical"
              type="password"
              autoComplete="off"
              name="cred_value"
              label="Value"
              placeholder={hook.has_credentials ? "Set: type a new one to replace it" : "Bearer …"}
              value={form.credValue}
              disabled={form.removeCredentials}
              onChange={(event) => set({ credValue: event.target.value })}
            />
          </div>
        )}
        {hook.has_credentials && (
          <CheckboxField
            size="md"
            label="Remove the credentials"
            checked={form.removeCredentials}
            onCheckedChange={(checked) => set({ removeCredentials: checked })}
          />
        )}
      </fieldset>

      <fieldset className="flex flex-col gap-3">
        <legend className="text-body-sm-medium text-primary">Pulling</legend>
        <CheckboxField
          size="md"
          label="The hook fetches records itself"
          description="On a schedule, through the same mapping and checks as a delivery; each record is in the log."
          checked={form.pulls}
          onCheckedChange={(checked) => set({ pulls: checked })}
        />
        {form.pulls && (
          <>
            {notion ? (
              <InputField
                size="md"
                orientation="vertical"
                name="database_id"
                label="Notion database"
                placeholder="https://www.notion.so/…"
                hint="Its id, or a link to it. Each pull reads the pages edited since the last one. Notion's events from other databases are ignored."
                value={form.databaseId}
                onChange={(event) => set({ databaseId: event.target.value })}
              />
            ) : (
              <>
                <div className="grid grid-cols-[1fr_3fr] gap-3">
                  <SelectField<string>
                    label="Method"
                    size="md"
                    value={form.method}
                    onValueChange={(value) => set({ method: value === "POST" ? "POST" : "GET" })}
                    options={[
                      { value: "GET", label: "GET" },
                      { value: "POST", label: "POST" },
                    ]}
                  />
                  <InputField
                    size="md"
                    orientation="vertical"
                    name="url"
                    label="Address"
                    placeholder="https://api.example.com/shifts?updated_after={$since}"
                    value={form.url}
                    onChange={(event) => set({ url: event.target.value })}
                  />
                </div>
                {form.method === "POST" && (
                  <TextAreaField
                    size="lg"
                    name="body"
                    label="Body (JSON)"
                    rows={4}
                    placeholder='{"filter": {"since": "{$since}"}}'
                    value={form.body}
                    onChange={(event) => set({ body: event.target.value })}
                  />
                )}
                <p className="text-body-xs-regular text-tertiary">
                  {"{$since}"} in the address or body is when the last pull that read the whole list began, for an API
                  that filters by time.
                </p>
                <InputField
                  size="md"
                  orientation="vertical"
                  name="pull_records_path"
                  label="Records in the answer"
                  placeholder="data"
                  hint="The path to the list in what the source answers. Empty: the answer is one record."
                  value={form.pullRecordsPath}
                  onChange={(event) => set({ pullRecordsPath: event.target.value })}
                />
                <div className="grid grid-cols-2 gap-3">
                  <InputField
                    size="md"
                    orientation="vertical"
                    name="cursor_path"
                    label="Next page's cursor in the answer"
                    placeholder="next_cursor"
                    value={form.cursorPath}
                    onChange={(event) => set({ cursorPath: event.target.value })}
                  />
                  <InputField
                    size="md"
                    orientation="vertical"
                    name="cursor_param"
                    label="Sent back as"
                    placeholder="cursor"
                    value={form.cursorParam}
                    onChange={(event) => set({ cursorParam: event.target.value })}
                  />
                </div>
              </>
            )}
            <InputField
              size="md"
              orientation="vertical"
              type="number"
              name="every_minutes"
              label="Every (minutes)"
              min={least}
              max={most}
              hint={`From ${least} to ${most}. The scheduled jobs run every 5 minutes.`}
              value={form.every}
              onChange={(event) => set({ every: event.target.value })}
            />
            <CheckboxField
              size="md"
              label="On"
              description="Off keeps the settings without pulling; Pull now still works."
              checked={form.pullEnabled}
              onCheckedChange={(checked) => set({ pullEnabled: checked })}
            />
          </>
        )}
      </fieldset>
    </StructureDialog>
  );
}

// ---- on the hook's page ----------------------------------------------------------------------------------------
function adapterWords(data: TTeamosHooks, hook: TTeamosHook) {
  return data.adapters.find((a) => a.key === hook.adapter)?.label ?? hook.adapter;
}

function proofWords(hook: TTeamosHook) {
  if (hook.adapter === "notion") return "Notion's signature (X-Notion-Signature)";
  if ("header" in hook.signature) return `A signature of the body in ${hook.signature.header}`;
  return 'The hook\'s secret, as "Authorization: Bearer" or in X-TeamOS-Secret';
}

function pullWords(hook: TTeamosHook) {
  const pull = hook.pull;
  if (!("every_minutes" in pull)) return "No: it takes deliveries only.";
  const what = isNotionPull(pull) ? `the Notion database ${pull.database_id}` : isJsonPull(pull) ? pull.url : "";
  return `${pull.enabled ? "Every" : "Off; set to every"} ${pull.every_minutes} minutes, from ${what}.`;
}

export function HookSource({
  workspaceSlug,
  projectId,
  data,
  hook,
  refresh,
}: {
  workspaceSlug: string;
  projectId: string;
  data: TTeamosHooks;
  hook: TTeamosHook;
  refresh: () => Promise<unknown>;
}) {
  const [editing, setEditing] = useState(false);
  const [pulling, setPulling] = useState(false);
  const { mutate } = useSWRConfig();
  const reloadLog = () =>
    mutate((key) => typeof key === "string" && key.startsWith(`TEAMOS_HOOK_DELIVERIES_${hook.id}_`));

  const save = async (input: TTeamosHookInput) => {
    await hooksService.change(workspaceSlug, projectId, hook.id, input);
    setToast({ type: "success", title: `Saved the source of "${hook.name}"` });
    await refresh();
  };

  const pullNow = async () => {
    setPulling(true);
    try {
      const result = await hooksService.pull(workspaceSlug, projectId, hook.id);
      if (result.error) setToast({ type: "error", title: "The pull stopped", message: result.error });
      else {
        const done = Object.entries(result.counts)
          .filter(([, n]) => n)
          .map(([key, n]) => `${n} ${key}`)
          .join(", ");
        setToast({ type: "success", title: "Pulled", message: done || "Nothing new." });
      }
    } catch (failure) {
      setToast({ type: "error", title: "Not pulled", message: toTeamosError(failure).message });
    } finally {
      setPulling(false);
    }
    await Promise.all([refresh(), reloadLog()]);
  };

  const verified = async () => {
    try {
      await hooksService.change(workspaceSlug, projectId, hook.id, { pending_verification: null });
    } catch (failure) {
      setToast({ type: "error", title: "Not saved", message: toTeamosError(failure).message });
    }
    await refresh();
  };

  const pulls = "every_minutes" in hook.pull;
  const modeLabel = data.modes.find((m) => m.key === hook.mode)?.label ?? hook.mode;

  return (
    <section aria-labelledby="teamos-hook-source" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex max-w-3xl flex-col gap-1">
          <h3 id="teamos-hook-source" className="text-body-md-medium text-primary">
            Source
          </h3>
          <p className="text-body-sm-regular text-secondary">
            Where the hook's records come from: delivered to its address, or fetched by the hook on a schedule.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {pulls && (
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Pull now"
              loading={pulling}
              disabled={hook.paused}
              onClick={() => void pullNow()}
            />
          )}
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label="Edit the source"
            onClick={() => setEditing(true)}
          />
        </div>
      </div>

      {hook.pending_verification_token && (
        <div role="status" className="flex flex-col gap-2 rounded-md border border-subtle bg-layer-1 p-3">
          <p className="text-body-sm-medium text-primary">Notion sent a verification token</p>
          <p className="text-body-sm-regular text-secondary">
            Paste it into Notion, where the subscription was made, to verify the hook's address. The hook keeps it as
            its signing key; it is shown here until you say it is done.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <code className="text-body-sm-regular break-all text-primary">{hook.pending_verification_token}</code>
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Copy"
              aria-label="Copy Notion's verification token"
              onClick={() => void copy(hook.pending_verification_token!, "verification token")}
            />
            <Button
              variant="primary"
              size="sm"
              stretch="auto"
              label="Done: it is in Notion"
              onClick={() => void verified()}
            />
          </div>
        </div>
      )}

      <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-2 text-body-sm-regular">
        <dt className="text-tertiary">A record</dt>
        <dd className="text-primary">
          {modeLabel}. {MODE_HELP[hook.mode]}
        </dd>
        <dt className="text-tertiary">Match key</dt>
        <dd className="text-primary">
          {hook.match_key ? (
            <>
              <code>{hook.match_key}</code>: shared with the project's other hooks that have it.
            </>
          ) : (
            "None: the hook finds only the work items it made."
          )}
        </dd>
        <dt className="text-tertiary">It reads</dt>
        <dd className="text-primary">
          {adapterWords(data, hook)}
          {hook.records_path ? `; each item of "${hook.records_path}" is one record` : ""}
        </dd>
        <dt className="text-tertiary">A sender proves itself by</dt>
        <dd className="flex flex-wrap items-center gap-2 text-primary">
          {proofWords(hook)}
          {(hook.adapter === "notion" || "header" in hook.signature) && (
            <SetOrNot set={hook.has_signing_key} what="Signing key" />
          )}
        </dd>
        <dt className="text-tertiary">Credentials</dt>
        <dd>
          <SetOrNot set={hook.has_credentials} what="Credentials" />
        </dd>
        <dt className="text-tertiary">Pulls</dt>
        <dd className="text-primary">{pullWords(hook)}</dd>
        {pulls && (
          <>
            <dt className="text-tertiary">Last pull</dt>
            <dd className="flex flex-col gap-1 text-primary">
              <span>
                {hook.pulled_at ? when(hook.pulled_at) : "Not yet"}
                {hook.pull_since ? ` · read up to ${when(hook.pull_since)}` : ""}
              </span>
              {hook.pull_error && <span className="text-danger-primary">{hook.pull_error}</span>}
            </dd>
          </>
        )}
      </dl>
      <SourceDialog data={data} hook={hook} open={editing} onClose={() => setEditing(false)} save={save} />
    </section>
  );
}
