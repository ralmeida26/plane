/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { observer } from "mobx-react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import useSWR from "swr";
import { Tab, Tabs, TabsList, TabsPanel } from "@makeplane/propel/components/tabs";
import { PageHead } from "@/components/core/page-title";
import { AdminAuditLog } from "@/teamos/components/admin/audit-log";
import { AdminIntakeTemplates } from "@/teamos/components/admin/intake-templates";
import { AdminSettings } from "@/teamos/components/admin/settings";
import { AdminSetup } from "@/teamos/components/admin/setup";
import { AdminTaskTypes } from "@/teamos/components/admin/task-types";
import { useTeamosAccess } from "@/teamos/hooks/use-teamos";

/** The tabs, as test-plane's Admin page had them; ?tab= opens one. */
const TABS = [
  ["setup", "Set up"],
  ["task-types", "Task types"],
  ["intake", "Intake templates"],
  ["settings", "Settings"],
  ["audit", "Audit log"],
] as const;
type TTab = (typeof TABS)[number][0];
const isTab = (value: string | null): value is TTab => TABS.some(([tab]) => tab === value);

/**
 * /:workspaceSlug/teamos/admin: where the company's set-up is kept, for an admin of the workspace or a role that
 * may manage the company set-up: the Tasks project and the scheduled rules, the task types, the intake templates, the
 * settings, and the audit log. Rebuilt from test-plane's static/admin.html.
 */
function AdminPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const router = useRouter();
  const searchParams = useSearchParams();
  const asked = searchParams.get("tab");
  const tab: TTab = isTab(asked) ? asked : "setup";
  const { getAccess, getError, fetchAccess, can } = useTeamosAccess();
  useSWR(slug ? `TEAMOS_ACCESS_${slug}` : null, () => fetchAccess(slug), {
    revalidateIfStale: false,
    revalidateOnFocus: false,
  });
  const access = getAccess(slug);
  const error = getError(slug);
  const allowed = can(slug, "can_edit_chart");

  return (
    <>
      <PageHead title="Admin" />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <div className="flex flex-col gap-2">
          <h1 className="text-h4-semibold text-primary">Admin</h1>
          <p className="max-w-2xl text-body-sm-regular text-secondary">
            Where the company&apos;s set-up is kept: the Tasks project and the scheduled rules, the task types, the
            intake templates, the settings, and the audit log of every change.
          </p>
        </div>
        {!access && error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            Your access could not be read: {error.message}
          </p>
        )}
        {!access && !error && <p className="text-body-sm-regular text-tertiary">Reading your access…</p>}
        {access && !allowed && (
          <div
            role="alert"
            className="flex max-w-2xl flex-col gap-1 rounded-md border border-subtle bg-layer-1 px-3 py-2 text-body-sm-regular text-secondary"
          >
            <span className="text-body-sm-medium text-primary">
              Only an admin of the workspace, or a role that may manage the company set-up, uses the Admin page.
            </span>
            <span>
              It is where the task set-up, task types, intake templates and settings are kept. Ask one of them when
              something there needs changing.
            </span>
          </div>
        )}
        {access && allowed && (
          <Tabs
            variant="underline"
            value={tab}
            onValueChange={(value) => {
              if (typeof value === "string" && isTab(value))
                router.push(`/${slug}/teamos/admin/${value === "setup" ? "" : `?tab=${value}`}`);
            }}
          >
            <TabsList>
              {TABS.map(([value, label]) => (
                <Tab key={value} value={value} label={label} />
              ))}
            </TabsList>
            <TabsPanel value="setup">
              <div className="pt-4">{tab === "setup" && <AdminSetup workspaceSlug={slug} />}</div>
            </TabsPanel>
            <TabsPanel value="task-types">
              <div className="pt-4">{tab === "task-types" && <AdminTaskTypes workspaceSlug={slug} />}</div>
            </TabsPanel>
            <TabsPanel value="intake">
              <div className="pt-4">{tab === "intake" && <AdminIntakeTemplates workspaceSlug={slug} />}</div>
            </TabsPanel>
            <TabsPanel value="settings">
              <div className="pt-4">{tab === "settings" && <AdminSettings workspaceSlug={slug} />}</div>
            </TabsPanel>
            <TabsPanel value="audit">
              <div className="pt-4">{tab === "audit" && <AdminAuditLog workspaceSlug={slug} />}</div>
            </TabsPanel>
          </Tabs>
        )}
      </div>
    </>
  );
}

export default observer(AdminPage);
