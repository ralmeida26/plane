/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import type { CSSProperties } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import useSWR, { mutate } from "swr";
import { Button } from "@makeplane/propel/components/button";
import { SelectField } from "@makeplane/propel/components/select-field";
import { setToast } from "@plane/blocks/toast";
import { PageHead } from "@/components/core/page-title";
import {
  DashboardDialog,
  SHARING_NOTE,
  WIDTH_WORDS,
  WidgetBody,
  WidgetDialog,
  heightWords,
} from "@/teamos/components/dashboards/common";
import { StructureDialog } from "@/teamos/components/structure/common";
import { toTeamosError } from "@/teamos/services/api.service";
import { dashboardsService } from "@/teamos/services/dashboards.service";
import type { TTeamosDashboardDetail, TTeamosWidget } from "@/teamos/types";

type TPlace = { id: string; width: number; height: number };

/** The widget in place i moves by `by` places, the others keep their order. */
function moved(layout: TPlace[], index: number, by: number): TPlace[] {
  const target = index + by;
  if (target < 0 || target >= layout.length) return layout;
  const next = [...layout];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

/** The layout with one widget's width or height changed. */
function resized(layout: TPlace[], id: string, change: Partial<TPlace>): TPlace[] {
  return layout.map((p) => (p.id === id ? Object.assign({}, p, change) : p));
}

/**
 * /:workspaceSlug/teamos/dashboards/:dashboardId: one dashboard, its widgets on a grid twelve columns wide, each
 * counting for the person looking. Whoever may change it adds, edits and removes widgets, and arranges them
 * (their order, width and height), then saves the layout at once.
 */
export default function DashboardPage() {
  const { workspaceSlug, dashboardId } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const id = dashboardId?.toString() ?? "";
  const router = useRouter();
  const key = slug && id ? `TEAMOS_DASHBOARD_${slug}_${id}` : null;
  const { data, error } = useSWR<TTeamosDashboardDetail>(key, () => dashboardsService.detail(slug, id));
  const [editing, setEditing] = useState(false);
  const [copying, setCopying] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [widget, setWidget] = useState<TTeamosWidget | "new" | null>(null);
  const [removing, setRemoving] = useState<TTeamosWidget | null>(null);
  const [layout, setLayout] = useState<TPlace[] | null>(null);
  const [savingLayout, setSavingLayout] = useState(false);

  const reload = () => mutate(key);
  const dashboard = data?.dashboard;
  const widgets = dashboard?.widgets ?? [];
  const byId = new Map(widgets.map((w) => [w.id, w]));
  const shown: TTeamosWidget[] = layout
    ? layout.flatMap((p) => {
        const w = byId.get(p.id);
        return w ? [Object.assign({}, w, { width: p.width, height: p.height })] : [];
      })
    : widgets;

  const saveLayout = async () => {
    if (!layout) return;
    setSavingLayout(true);
    try {
      await dashboardsService.change(slug, id, { layout });
      setToast({ type: "success", title: "Saved the layout" });
      setLayout(null);
      await reload();
    } catch (failure) {
      setToast({ type: "error", title: "The layout was not saved", message: toTeamosError(failure).message });
    } finally {
      setSavingLayout(false);
    }
  };

  return (
    <>
      <PageHead title={dashboard?.name ?? "Dashboard"} />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <Link href={`/${slug}/teamos/dashboards/`} className="text-body-sm-regular text-secondary hover:underline">
          All dashboards
        </Link>
        {error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            The dashboard could not be read: {toTeamosError(error).message}
          </p>
        )}
        {!data && !error && <p className="text-body-sm-regular text-tertiary">Reading the dashboard…</p>}
        {data && dashboard && (
          <>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="flex max-w-2xl flex-col gap-1">
                <h1 className="text-h4-semibold text-primary">{dashboard.name}</h1>
                {dashboard.description && (
                  <p className="text-body-sm-regular text-secondary">{dashboard.description}</p>
                )}
                <p className="text-body-sm-medium text-secondary">
                  {dashboard.project
                    ? `Counts ${dashboard.project.name} (${dashboard.project.identifier})`
                    : "Counts all the projects of whoever is looking"}
                </p>
                <p className="text-body-xs-regular text-tertiary">
                  {dashboard.mine ? "Yours. " : `${dashboard.owner?.name ?? "Its owner left"}'s. `}
                  {dashboard.sharing === "workspace" ? SHARING_NOTE.workspace : SHARING_NOTE.private}
                </p>
              </div>
              {!layout && (
                <div className="flex flex-wrap gap-2">
                  {dashboard.can_edit && (
                    <>
                      <Button
                        variant="primary"
                        size="md"
                        stretch="auto"
                        label="Add a widget"
                        onClick={() => setWidget("new")}
                      />
                      {widgets.length > 1 && (
                        <Button
                          variant="secondary"
                          size="md"
                          stretch="auto"
                          label="Arrange"
                          onClick={() =>
                            setLayout(widgets.map((w) => ({ id: w.id, width: w.width, height: w.height })))
                          }
                        />
                      )}
                      <Button
                        variant="secondary"
                        size="md"
                        stretch="auto"
                        label="Edit the dashboard"
                        onClick={() => setEditing(true)}
                      />
                      <Button
                        variant="secondary"
                        size="md"
                        stretch="auto"
                        label="Delete the dashboard"
                        onClick={() => setDeleting(true)}
                      />
                    </>
                  )}
                  <Button
                    variant="secondary"
                    size="md"
                    stretch="auto"
                    label="Make a copy"
                    onClick={() => setCopying(true)}
                  />
                </div>
              )}
              {layout && (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-body-sm-regular text-secondary">
                    Move and size the widgets, then save the layout.
                  </span>
                  <Button
                    variant="primary"
                    size="md"
                    stretch="auto"
                    label="Save the layout"
                    disabled={savingLayout}
                    onClick={() => void saveLayout()}
                  />
                  <Button variant="secondary" size="md" stretch="auto" label="Cancel" onClick={() => setLayout(null)} />
                </div>
              )}
            </div>

            {widgets.length === 0 ? (
              <p className="text-body-sm-regular text-secondary">
                {dashboard.can_edit
                  ? "No widgets yet: add one with Add a widget."
                  : "No widgets yet: its owner has not added any."}
              </p>
            ) : (
              <ol
                aria-label="Widgets"
                className="grid grid-cols-1 gap-4 md:grid-cols-12"
                style={{ gridAutoRows: "minmax(8rem, auto)" }}
              >
                {shown.map((w, index) => (
                  <li
                    key={w.id}
                    aria-label={w.title}
                    className="flex min-w-0 flex-col gap-2 rounded-md border border-subtle bg-layer-1 p-4 md:col-span-(--w) md:row-span-(--h)"
                    // Its size, from the medium breakpoint up; below it every widget takes the whole width.
                    style={{ "--w": w.width, "--h": w.height } as CSSProperties}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <h2 className="truncate text-body-sm-medium text-primary" title={w.title}>
                        {w.title}
                      </h2>
                      {dashboard.can_edit && !layout && (
                        <div className="flex flex-shrink-0 gap-1">
                          <Button
                            variant="ghost"
                            size="sm"
                            stretch="auto"
                            label="Edit"
                            aria-label={`Edit ${w.title}`}
                            onClick={() => setWidget(w)}
                          />
                          <Button
                            variant="ghost"
                            size="sm"
                            stretch="auto"
                            label="Remove"
                            aria-label={`Remove ${w.title}`}
                            onClick={() => setRemoving(w)}
                          />
                        </div>
                      )}
                    </div>
                    {layout ? (
                      <div className="flex flex-col gap-2">
                        <div className="flex gap-1">
                          <Button
                            variant="secondary"
                            size="sm"
                            stretch="auto"
                            label="Earlier"
                            aria-label={`Move ${w.title} earlier`}
                            disabled={index === 0}
                            onClick={() => setLayout(moved(layout, index, -1))}
                          />
                          <Button
                            variant="secondary"
                            size="sm"
                            stretch="auto"
                            label="Later"
                            aria-label={`Move ${w.title} later`}
                            disabled={index === layout.length - 1}
                            onClick={() => setLayout(moved(layout, index, 1))}
                          />
                        </div>
                        <div className="flex flex-wrap gap-2">
                          <SelectField<string>
                            label="Width"
                            width="fit"
                            size="md"
                            value={String(w.width)}
                            onValueChange={(value) => setLayout(resized(layout, w.id, { width: Number(value) }))}
                            options={data.widths.map((n) => ({ value: String(n), label: WIDTH_WORDS[n] ?? String(n) }))}
                          />
                          <SelectField<string>
                            label="Height"
                            width="fit"
                            size="md"
                            value={String(w.height)}
                            onValueChange={(value) => setLayout(resized(layout, w.id, { height: Number(value) }))}
                            options={data.heights.map((n) => ({ value: String(n), label: heightWords(n) }))}
                          />
                        </div>
                      </div>
                    ) : (
                      <WidgetBody workspaceSlug={slug} dashboardId={id} widget={w} choices={data} />
                    )}
                  </li>
                ))}
              </ol>
            )}

            <DashboardDialog
              open={editing}
              dashboard={dashboard}
              choices={data}
              onClose={() => setEditing(false)}
              save={async (input) => {
                await dashboardsService.change(slug, id, input);
                setToast({ type: "success", title: "Saved the dashboard" });
                await reload();
              }}
            />
            <DashboardDialog
              open={copying}
              dashboard={null}
              choices={data}
              starts={[
                {
                  id: `copy:${dashboard.id}`,
                  label: `A copy of "${dashboard.name}"`,
                  name: `Copy of ${dashboard.name}`,
                  project: dashboard.project?.id,
                  description: `A dashboard of your own with a copy of each of its ${widgets.length} widgets, which you then change as you like. This one stays as it is.`,
                },
              ]}
              start={`copy:${dashboard.id}`}
              onClose={() => setCopying(false)}
              save={async (input) => {
                const answer = await dashboardsService.add(slug, input);
                setToast({ type: "success", title: `Made the dashboard "${answer.dashboard.name}"` });
                await mutate(`TEAMOS_DASHBOARDS_${slug}`);
                setCopying(false);
                router.push(`/${slug}/teamos/dashboards/${answer.dashboard.id}/`);
              }}
            />
            <WidgetDialog
              open={widget !== null}
              widget={widget === "new" ? null : widget}
              choices={data}
              onClose={() => setWidget(null)}
              save={async (input) => {
                if (widget === "new") {
                  const answer = await dashboardsService.addWidget(slug, id, input);
                  setToast({ type: "success", title: `Added "${answer.widget.title}"` });
                } else if (widget) {
                  await dashboardsService.changeWidget(slug, id, widget.id, input);
                  setToast({ type: "success", title: "Saved the widget" });
                }
                await reload();
              }}
            />
            <StructureDialog
              open={removing !== null}
              title={`Remove "${removing?.title ?? ""}"`}
              submitLabel="Remove the widget"
              danger
              onClose={() => setRemoving(null)}
              onSubmit={async () => {
                if (!removing) return;
                const answer = await dashboardsService.removeWidget(slug, id, removing.id);
                setToast({ type: "success", title: answer.done });
                await reload();
              }}
            >
              <p className="text-body-sm-regular text-secondary">
                The widget goes from this dashboard. The work items it counted stay as they are.
              </p>
            </StructureDialog>
            <StructureDialog
              open={deleting}
              title={`Delete "${dashboard.name}"`}
              submitLabel="Delete the dashboard"
              danger
              onClose={() => setDeleting(false)}
              onSubmit={async () => {
                const answer = await dashboardsService.remove(slug, id);
                setToast({ type: "success", title: answer.done });
                await mutate(`TEAMOS_DASHBOARDS_${slug}`);
                router.push(`/${slug}/teamos/dashboards/`);
              }}
            >
              <p className="text-body-sm-regular text-secondary">
                {dashboard.sharing === "workspace"
                  ? "The dashboard and its widgets go, for everyone it is shared with. The work items stay as they are."
                  : "The dashboard and its widgets go. The work items stay as they are."}
              </p>
            </StructureDialog>
          </>
        )}
      </div>
    </>
  );
}
