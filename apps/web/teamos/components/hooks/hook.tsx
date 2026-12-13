/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * One hook's page: its address and secret, template and mapping, its buttons, and its delivery log, newest first,
 * each delivery with its result; a refused one with the reason the sender got, and what was sent when it was kept.
 */

import { useState } from "react";
import type { ReactNode } from "react";
import Link from "next/link";
import { useNavigate } from "react-router";
import useSWR from "swr";
import { Badge } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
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
import { SelectField } from "@makeplane/propel/components/select-field";
import { setToast } from "@plane/blocks/toast";
import { renderFormattedDate } from "@plane/utils";
import { PageError } from "@/teamos/components/page-error";
import { StructureTable, cell, plural } from "@/teamos/components/structure/common";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosDelivery, TTeamosDeliveryDetail, TTeamosDeliveryResult, TTeamosHooks } from "@/teamos/types";
import {
  RESULT_BADGES,
  RESULT_LABELS,
  copy,
  hooksService,
  templateWords,
  useHookActions,
  useHooks,
  when,
} from "./hooks";
import { HookSource } from "./source";

const ALL = "all";
const PAGE = 50;

/** A delivery's size, in bytes or KB. */
const sizeOf = (bytes: number) => (bytes < 1024 ? `${bytes} bytes` : `${Math.round(bytes / 1024)} KB`);

/** What was sent, as it was sent, or laid out when it is JSON. */
function laidOut(body: string): string {
  try {
    return JSON.stringify(JSON.parse(body), null, 2);
  } catch {
    return body;
  }
}

function WorkItemLink({ delivery }: { delivery: TTeamosDelivery }) {
  const item = delivery.work_item;
  if (!item) return <>—</>;
  return (
    <span className="flex flex-col">
      <Link href={item.url} className="whitespace-nowrap text-accent-primary hover:underline">
        {item.key}
      </Link>
      <span className="text-body-xs-regular text-tertiary">
        {item.name}
        {item.gone ? ` (${item.gone})` : ""}
      </span>
    </span>
  );
}

// ---- one delivery ---------------------------------------------------------------------------------------------
function DeliveryDialog({
  workspaceSlug,
  projectId,
  hookId,
  delivery,
  onClose,
}: {
  workspaceSlug: string;
  projectId: string;
  hookId: string;
  delivery: TTeamosDelivery | null;
  onClose: () => void;
}) {
  // The last delivery opened stays in the dialog while it closes, so it does not empty as it fades.
  const [last, setLast] = useState<TTeamosDelivery | null>(delivery);
  if (delivery && delivery !== last) setLast(delivery);
  const { data, error } = useSWR<TTeamosDeliveryDetail>(
    last ? `TEAMOS_HOOK_DELIVERY_${last.id}` : null,
    () => hooksService.delivery(workspaceSlug, projectId, hookId, last!.id),
    { revalidateOnFocus: false }
  );
  const rows: [string, ReactNode][] = last
    ? [
        ["When", when(last.at)],
        ["Result", `${RESULT_LABELS[last.result]} (${last.status})`],
        ["Came", last.channel === "pull" ? "Pulled by the hook" : "Delivered to the hook"],
        ...(last.reason ? ([["Reason", last.reason]] as [string, string][]) : []),
        ...(last.code ? ([["Code", last.code]] as [string, string][]) : []),
        ["Work item", <WorkItemLink key="item" delivery={last} />],
        ["External id", last.external_id ?? "—"],
        ["From", last.sender ?? "—"],
        ["Size", sizeOf(last.size)],
      ]
    : [];
  return (
    <Dialog
      open={delivery !== null}
      onOpenChange={(isOpen) => {
        if (!isOpen) onClose();
      }}
    >
      <DialogContent size="lg">
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>{last ? `The delivery of ${when(last.at)}` : "The delivery"}</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogBody tabIndex={0}>
            <div className="flex flex-col gap-4">
              <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-2 text-body-sm-regular">
                {rows.map(([label, value]) => (
                  <div key={label} className="contents">
                    <dt className="text-tertiary">{label}</dt>
                    <dd className="break-words text-primary">{value}</dd>
                  </div>
                ))}
              </dl>
              <div className="flex flex-col gap-1">
                <p className="text-body-sm-medium text-primary">What was sent</p>
                {error && (
                  <p role="alert" className="text-body-sm-regular text-danger-primary">
                    {toTeamosError(error).message}
                  </p>
                )}
                {!error && !data && <p className="text-body-sm-regular text-tertiary">Loading…</p>}
                {data && data.body === null && <p className="text-body-sm-regular text-tertiary">{data.body_note}</p>}
                {data && data.body !== null && (
                  <pre className="max-h-96 overflow-auto rounded-md bg-layer-1 p-3 text-body-xs-regular text-primary">
                    {laidOut(data.body)}
                  </pre>
                )}
              </div>
            </div>
          </DialogBody>
        </DialogMain>
        <DialogActions>
          <Button variant="primary" size="md" stretch="auto" label="Close" onClick={onClose} />
        </DialogActions>
      </DialogContent>
    </Dialog>
  );
}

// ---- the log ---------------------------------------------------------------------------------------------------
export function DeliveryLog({
  workspaceSlug,
  projectId,
  hookId,
}: {
  workspaceSlug: string;
  projectId: string;
  hookId: string;
}) {
  const [result, setResult] = useState<TTeamosDeliveryResult | typeof ALL>(ALL);
  const [older, setOlder] = useState<TTeamosDelivery[]>([]);
  const [more, setMore] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState<TTeamosDelivery | null>(null);
  const filter = result === ALL ? undefined : result;
  const { data, error, mutate } = useSWR(`TEAMOS_HOOK_DELIVERIES_${hookId}_${result}`, () =>
    hooksService.deliveries(workspaceSlug, projectId, hookId, { result: filter, limit: PAGE })
  );
  const shown = [...(data?.deliveries ?? []), ...older];
  const hasMore = more ?? data?.more ?? false;

  const choose = (value: TTeamosDeliveryResult | typeof ALL) => {
    setResult(value);
    setOlder([]);
    setMore(null);
  };

  const reload = async () => {
    setOlder([]);
    setMore(null);
    await mutate();
  };

  const loadMore = async () => {
    const last = shown[shown.length - 1];
    if (!last) return;
    setLoading(true);
    try {
      const page = await hooksService.deliveries(workspaceSlug, projectId, hookId, {
        result: filter,
        before: last.at,
        limit: PAGE,
      });
      setOlder((current) => [...current, ...page.deliveries]);
      setMore(page.more);
    } catch (failure) {
      setToast({ type: "error", title: "Not loaded", message: toTeamosError(failure).message });
    } finally {
      setLoading(false);
    }
  };

  return (
    <section aria-labelledby="teamos-hook-log" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div className="flex flex-col gap-1">
          <h3 id="teamos-hook-log" className="text-body-md-medium text-primary">
            Delivery log
          </h3>
          <p className="text-body-sm-regular text-secondary">
            {data
              ? `${plural(data.counts.created, "work item")} created, ${data.counts.updated} updated, ${plural(data.counts.refused, "record")} refused, ${data.counts.ignored} ignored.`
              : "Each delivery, and each pulled record, with its result, newest first."}{" "}
            Deliveries the rate limit turned away are not logged.
          </p>
        </div>
        <div className="flex items-end gap-2">
          <SelectField<string>
            label="Show"
            size="md"
            value={result}
            onValueChange={(value) => choose((value as TTeamosDeliveryResult) ?? ALL)}
            options={[
              { value: ALL, label: "Every delivery" },
              { value: "created", label: "Created" },
              { value: "updated", label: "Updated" },
              { value: "refused", label: "Refused" },
              { value: "ignored", label: "Ignored" },
            ]}
          />
          <Button variant="secondary" size="sm" stretch="auto" label="Reload" onClick={() => void reload()} />
        </div>
      </div>
      {error && <PageError error={error} />}
      {!error && !data && <p className="text-body-sm-regular text-tertiary">Loading the log…</p>}
      {data && (
        <StructureTable
          head={["When", "Result", "Work item", "External id", "Reason", ""]}
          empty={
            result === ALL
              ? "Nothing yet: send a delivery to the hook's address, or pull its source."
              : `No ${RESULT_LABELS[result].toLowerCase()} records.`
          }
        >
          {shown.map((delivery) => (
            <tr key={delivery.id}>
              <td className={`${cell} whitespace-nowrap`}>{when(delivery.at)}</td>
              <td className={cell}>
                <span className="flex items-center gap-2 whitespace-nowrap">
                  <Badge variant={RESULT_BADGES[delivery.result]} size="sm" label={RESULT_LABELS[delivery.result]} />
                  <span className="text-tertiary">{delivery.status}</span>
                  {delivery.channel === "pull" && <Badge variant="neutral" size="sm" label="Pulled" />}
                </span>
              </td>
              <td className={cell}>
                <WorkItemLink delivery={delivery} />
              </td>
              <td className={`${cell} break-words`}>{delivery.external_id ?? "—"}</td>
              <td className={`${cell} ${delivery.reason ? "text-danger-primary" : ""}`}>{delivery.reason ?? "—"}</td>
              <td className={cell}>
                <Button
                  variant="ghost"
                  size="sm"
                  stretch="auto"
                  label="Details"
                  aria-label={`The delivery of ${when(delivery.at)}`}
                  onClick={() => setOpen(delivery)}
                />
              </td>
            </tr>
          ))}
        </StructureTable>
      )}
      {hasMore && (
        <div>
          <Button
            variant="secondary"
            size="sm"
            stretch="auto"
            label="Show older deliveries"
            loading={loading}
            onClick={() => void loadMore()}
          />
        </div>
      )}
      <DeliveryDialog
        workspaceSlug={workspaceSlug}
        projectId={projectId}
        hookId={hookId}
        delivery={open}
        onClose={() => setOpen(null)}
      />
    </section>
  );
}

// ---- the page --------------------------------------------------------------------------------------------------
function Mapping({ data, hookId }: { data: TTeamosHooks; hookId: string }) {
  const hook = data.hooks.find((h) => h.id === hookId)!;
  const { fields, ...parts } = hook.mapping;
  const template = hook.template ?? data.templates.find((t) => t.is_default) ?? null;
  const fieldLabels = new Map(
    (data.templates.find((t) => t.id === template?.id)?.fields ?? []).map((f) => [f.key, f.label])
  );
  const rows: [string, string][] = [
    ...data.targets.filter((t) => parts[t.key]).map((t) => [t.label, parts[t.key]!] as [string, string]),
    ...Object.entries(fields ?? {}).map(([key, pattern]) => [fieldLabels.get(key) ?? key, pattern] as [string, string]),
  ];
  if (!rows.length) return <p className="text-body-sm-regular text-tertiary">Nothing is mapped.</p>;
  return (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-body-sm-regular">
      {rows.map(([label, pattern]) => (
        <div key={label} className="contents">
          <dt className="text-tertiary">{label}</dt>
          <dd className="font-mono text-primary">{pattern}</dd>
        </div>
      ))}
    </dl>
  );
}

export function TeamosHookPage({
  workspaceSlug,
  projectId,
  hookId,
}: {
  workspaceSlug: string;
  projectId: string;
  hookId: string;
}) {
  const navigate = useNavigate();
  const list = `/${workspaceSlug}/settings/projects/${projectId}/hooks/`;
  const { data, error, mutate } = useHooks(workspaceSlug, projectId);
  const actions = useHookActions(
    workspaceSlug,
    projectId,
    data,
    () => mutate(),
    () => void navigate(list)
  );

  if (error) return <PageError error={error} />;
  if (!data) return <p className="text-body-sm-regular text-tertiary">Loading the hook…</p>;
  const hook = data.hooks.find((h) => h.id === hookId);
  if (!hook)
    return (
      <PageError
        error={`There is no such hook in the ${data.project.name} project: it may have been removed. The project's hooks are under Hooks in its settings.`}
      />
    );
  const rate = data.limits.rate.split("/")[0];

  return (
    <div className="flex flex-col gap-6">
      <section aria-labelledby="teamos-hook" className="flex flex-col gap-4">
        <Link href={list} className="text-body-sm-regular text-accent-primary hover:underline">
          ← The hooks of {data.project.name}
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex max-w-3xl flex-col gap-1">
            <h2 id="teamos-hook" className="flex items-center gap-2 text-body-md-medium text-primary">
              {hook.name}
              {hook.paused && <Badge variant="warning" size="sm" label="Paused" />}
            </h2>
            {hook.about && <p className="text-body-sm-regular text-secondary">{hook.about}</p>}
            {hook.paused && (
              <p className="text-body-sm-regular text-secondary">
                Paused: deliveries are refused, with the reason, until it is turned back on.
              </p>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" stretch="auto" label="Edit" onClick={() => actions.edit(hook)} />
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label={hook.paused ? "Turn on" : "Pause"}
              onClick={() => void actions.pause(hook)}
            />
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="New secret"
              onClick={() => actions.newSecret(hook)}
            />
            <Button variant="danger" size="sm" stretch="auto" label="Remove" onClick={() => actions.remove(hook)} />
          </div>
        </div>
        <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-2 text-body-sm-regular">
          <dt className="text-tertiary">Address</dt>
          <dd className="flex flex-wrap items-center gap-2 text-primary">
            <code className="break-all">{hook.url}</code>
            <Button
              variant="ghost"
              size="sm"
              stretch="auto"
              label="Copy"
              aria-label="Copy the address"
              onClick={() => void copy(hook.url, "address")}
            />
          </dd>
          <dt className="text-tertiary">Secret</dt>
          <dd className="text-primary">
            Ends in …{hook.secret_hint}, made {renderFormattedDate(hook.secret_made_at)}.{" "}
            {hook.adapter === "notion" || "header" in hook.signature
              ? "Not used: this hook checks a signature instead (Source, below)."
              : 'Sent as "Authorization: Bearer" or in X-TeamOS-Secret; it was shown once, when it was made.'}
          </dd>
          <dt className="text-tertiary">Template</dt>
          <dd className={hook.template_removed ? "text-danger-primary" : "text-primary"}>
            {templateWords(data, hook)}
          </dd>
          <dt className="text-tertiary">Limits</dt>
          <dd className="text-primary">
            {rate} deliveries a minute from one sender, each a JSON object of up to{" "}
            {Math.round(data.limits.max_delivery_bytes / 1024)} KB.
          </dd>
          <dt className="text-tertiary">Changed</dt>
          <dd className="text-primary">
            {renderFormattedDate(hook.updated_at)}
            {hook.updated_by_name ? ` · ${hook.updated_by_name}` : ""}
          </dd>
        </dl>
        <div className="flex flex-col gap-2">
          <h3 className="text-body-sm-medium text-primary">Where each part is in the sender's JSON</h3>
          <Mapping data={data} hookId={hook.id} />
        </div>
      </section>
      <HookSource
        workspaceSlug={workspaceSlug}
        projectId={projectId}
        data={data}
        hook={hook}
        refresh={() => mutate()}
      />
      <DeliveryLog workspaceSlug={workspaceSlug} projectId={projectId} hookId={hook.id} />
      {actions.dialogs}
    </div>
  );
}
