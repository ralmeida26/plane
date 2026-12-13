/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { setToast } from "@plane/blocks/toast";
import { renderFormattedDate } from "@plane/utils";
import { PageHead } from "@/components/core/page-title";
import { DashboardDialog } from "@/teamos/components/dashboards/common";
import { StructureTable, cell } from "@/teamos/components/structure/common";
import { plural } from "@/teamos/components/tasks/common";
import { dashboardsService } from "@/teamos/services/dashboards.service";
import type { TTeamosDashboard } from "@/teamos/types";

/**
 * /:workspaceSlug/teamos/dashboards: the dashboards the person sees, their own and those shared with the
 * workspace, and "New dashboard". test-plane had one Dashboard page, the same for everyone (static/dashboard.html).
 */
export default function DashboardsPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const router = useRouter();
  const [adding, setAdding] = useState(false);
  const { data, error } = useSWR(slug ? `TEAMOS_DASHBOARDS_${slug}` : null, () => dashboardsService.list(slug));

  const rows = (list: TTeamosDashboard[]) =>
    list.map((d) => (
      <tr key={d.id} aria-label={d.name} className="border-t border-subtle">
        <td className={cell}>
          <Link
            href={`/${slug}/teamos/dashboards/${d.id}/`}
            className="text-body-sm-medium text-primary hover:underline"
          >
            {d.name}
          </Link>
          {d.description && <p className="text-body-xs-regular text-tertiary">{d.description}</p>}
        </td>
        <td className={cell}>{d.project ? `${d.project.name} (${d.project.identifier})` : "All your projects"}</td>
        <td className={cell}>{d.mine ? "You" : (d.owner?.name ?? "Nobody (its owner left)")}</td>
        <td className={cell}>{d.sharing === "workspace" ? "Everyone in the workspace" : "Only you"}</td>
        <td className={cell}>{plural(d.widget_count, "widget")}</td>
        <td className={cell}>{renderFormattedDate(d.updated_at) ?? ""}</td>
      </tr>
    ));

  const mine = data?.dashboards.filter((d) => d.mine) ?? [];
  const shared = data?.dashboards.filter((d) => !d.mine) ?? [];
  const head = ["Name", "Project", "Owner", "Who sees it", "Widgets", "Changed"];

  return (
    <>
      <PageHead title="Dashboards" />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex max-w-2xl flex-col gap-2">
            <h1 className="text-h4-semibold text-primary">Dashboards</h1>
            <p className="text-body-sm-regular text-secondary">
              Dashboards made of widgets, each counting work items from Plane as they are now. Each counts one project,
              picked when you make it, or all your projects. Make your own, empty, from a template or as a copy of one
              you see; keep it to yourself or share it with the workspace: everyone who opens a dashboard sees the
              figures of the projects they are in, and nothing else.
            </p>
          </div>
          {data && (
            <Button variant="primary" size="md" stretch="auto" label="New dashboard" onClick={() => setAdding(true)} />
          )}
        </div>
        {error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            The dashboards could not be read: {(error as Error).message}
          </p>
        )}
        {!data && !error && <p className="text-body-sm-regular text-tertiary">Reading the dashboards…</p>}
        {data && (
          <>
            <section aria-label="Your dashboards" className="flex flex-col gap-2">
              <h2 className="text-h5-semibold text-primary">Your dashboards</h2>
              <StructureTable head={head} empty="You have no dashboard yet: make one with New dashboard.">
                {rows(mine)}
              </StructureTable>
            </section>
            <section aria-label="Shared with the workspace" className="flex flex-col gap-2">
              <h2 className="text-h5-semibold text-primary">Shared with the workspace</h2>
              <StructureTable head={head} empty="Nobody has shared a dashboard with the workspace yet.">
                {rows(shared)}
              </StructureTable>
            </section>
            <DashboardDialog
              open={adding}
              dashboard={null}
              choices={data}
              starts={[
                { id: "empty", label: "Nothing: an empty dashboard" },
                ...data.templates.map((t) => ({
                  id: `template:${t.id}`,
                  label: `The template "${t.name}"`,
                  name: t.name,
                  description: `${t.description} (${plural(t.widget_count, "widget")}, which you then change as you like.)`,
                })),
                ...data.dashboards.map((d) => ({
                  id: `copy:${d.id}`,
                  label: `A copy of "${d.name}"`,
                  name: `Copy of ${d.name}`,
                  project: d.project?.id,
                  description: `A copy of each of its ${plural(d.widget_count, "widget")}. "${d.name}" stays as it is.`,
                })),
              ]}
              onClose={() => setAdding(false)}
              save={async (input) => {
                const answer = await dashboardsService.add(slug, input);
                setToast({ type: "success", title: `Made the dashboard "${answer.dashboard.name}"` });
                router.push(`/${slug}/teamos/dashboards/${answer.dashboard.id}/`);
              }}
            />
          </>
        )}
      </div>
    </>
  );
}
