/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { Badge } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { renderFormattedDate, renderFormattedTime } from "@plane/utils";
import { StructureTable, cell } from "@/teamos/components/structure/common";
import { adminService } from "@/teamos/services/admin.service";
import type { TTeamosAuditQuery } from "@/teamos/services/admin.service";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosAuditEntry } from "@/teamos/types";

/** The trail's areas (models/activity.py AuditArea), as the log names them. */
export const AREAS: Record<string, string> = {
  chart: "Org chart",
  tickets: "Tasks",
  settings: "Settings",
  workspace: "Workspace settings",
  project: "Project settings",
};
const ALL = "all";
const PAGE = 100;

/** A change, with a task's key as a link to its work item. */
function Summary({ workspaceSlug, entry }: { workspaceSlug: string; entry: TTeamosAuditEntry }) {
  if (!entry.key || !entry.summary.startsWith(entry.key)) return <>{entry.summary}</>;
  return (
    <>
      <Link href={`/${workspaceSlug}/browse/${entry.key}/`} className="text-accent-primary hover:underline">
        {entry.key}
      </Link>
      {entry.summary.slice(entry.key.length)}
    </>
  );
}

/**
 * Admin › Audit log: who changed what, newest first (audit.trail): TeamOS's own changes, and Plane's history of
 * the Tasks project's work items. Filters by area, words, and from and to dates; a page of 100, then older ones.
 * Rebuilt from test-plane's "Audit log" tab (static/admin.html, org/home.py).
 */
export function AdminAuditLog({ workspaceSlug }: { workspaceSlug: string }) {
  const [area, setArea] = useState(ALL);
  const [words, setWords] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  /** What the list was asked with: the words apply on Search, the rest at once. */
  const [asked, setAsked] = useState("");
  const query: TTeamosAuditQuery = { area: area === ALL ? undefined : area, q: asked, from, to };
  const key = JSON.stringify(query);
  const first = useSWR(["TEAMOS_AUDIT", workspaceSlug, key], () => adminService.trail(workspaceSlug, query), {
    revalidateOnFocus: false,
  });
  /** The older pages read for this query. */
  const [older, setOlder] = useState<{ key: string; entries: TTeamosAuditEntry[]; next: string | null } | null>(null);
  const [reading, setReading] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);
  const mine = older?.key === key ? older : null;
  const entries = [...(first.data?.entries ?? []), ...(mine?.entries ?? [])];
  const next = mine ? mine.next : (first.data?.next_before ?? null);
  const filtered = area !== ALL || asked || from || to;

  const readOlder = async () => {
    if (!next) return;
    setReading(true);
    setMoreError(null);
    try {
      const page = await adminService.trail(workspaceSlug, { ...query, before: next });
      setOlder({ key, entries: [...(mine?.entries ?? []), ...page.entries], next: page.next_before });
    } catch (failure) {
      setMoreError(toTeamosError(failure).message);
    } finally {
      setReading(false);
    }
  };

  return (
    <section aria-labelledby="admin-audit" className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 id="admin-audit" className="text-body-md-medium text-primary">
          Audit log
        </h2>
        <p className="max-w-3xl text-body-sm-regular text-secondary">
          Who changed what, newest first: the changes TeamOS recorded (org chart, settings, task types, intake
          templates, escalations, Plane&apos;s workspace and project settings) together with Plane&apos;s own history of
          the Tasks project&apos;s work items. &quot;System&quot; is TeamOS itself, when a scheduled rule acted.
        </p>
      </div>
      <form
        aria-label="Filters"
        className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          setAsked(words.trim());
        }}
      >
        <div className="w-48">
          <SelectField<string>
            label="Area"
            width="fit"
            size="md"
            value={area}
            onValueChange={(value) => setArea(value ?? ALL)}
            options={[
              { value: ALL, label: "All areas" },
              ...Object.entries(AREAS).map(([value, label]) => ({ value, label })),
            ]}
          />
        </div>
        <div className="min-w-64 flex-1">
          <InputField
            size="md"
            orientation="vertical"
            name="q"
            label="Find"
            placeholder="Words, a person, or a task's key"
            value={words}
            onChange={(event) => setWords(event.target.value)}
          />
        </div>
        <div className="w-40">
          <InputField
            size="md"
            orientation="vertical"
            name="from"
            type="date"
            label="From"
            value={from}
            onChange={(event) => setFrom(event.target.value)}
          />
        </div>
        <div className="w-40">
          <InputField
            size="md"
            orientation="vertical"
            name="to"
            type="date"
            label="To"
            value={to}
            onChange={(event) => setTo(event.target.value)}
          />
        </div>
        <Button type="submit" variant="secondary" size="md" stretch="auto" label="Search" />
        {filtered && (
          <Button
            variant="ghost"
            size="md"
            stretch="auto"
            label="Clear the filters"
            onClick={() => {
              setArea(ALL);
              setWords("");
              setAsked("");
              setFrom("");
              setTo("");
            }}
          />
        )}
      </form>
      {first.error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          The audit log could not be read: {toTeamosError(first.error).message}
        </p>
      )}
      {!first.data && !first.error && <p className="text-body-sm-regular text-tertiary">Reading the audit log…</p>}
      {first.data && (
        <>
          <StructureTable
            head={["When", "Who", "Area", "Change"]}
            empty={filtered ? "No change matches the filters." : "No changes yet."}
          >
            {entries.map((entry) => (
              <tr key={`${entry.source}-${entry.id}`}>
                <td className={`${cell} whitespace-nowrap`}>
                  {renderFormattedDate(entry.at)} {renderFormattedTime(entry.at)}
                </td>
                <td className={cell}>{entry.actor.name}</td>
                <td className={`${cell} whitespace-nowrap`}>
                  <Badge variant="neutral" size="sm" label={AREAS[entry.area] ?? entry.area} />
                </td>
                <td className={cell}>
                  <Summary workspaceSlug={workspaceSlug} entry={entry} />
                </td>
              </tr>
            ))}
          </StructureTable>
          {moreError && (
            <p role="alert" className="text-body-sm-regular text-danger-primary">
              The older changes could not be read: {moreError}
            </p>
          )}
          {next && (
            <div>
              <Button
                variant="secondary"
                size="sm"
                stretch="auto"
                label={`Show ${PAGE} older changes`}
                loading={reading}
                onClick={() => void readOlder()}
              />
            </div>
          )}
        </>
      )}
    </section>
  );
}
