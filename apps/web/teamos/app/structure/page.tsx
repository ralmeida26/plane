/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { observer } from "mobx-react";
import { useParams, useSearchParams } from "next/navigation";
import { useRouter } from "next/navigation";
import useSWR from "swr";
import { Tab, Tabs, TabsList, TabsPanel } from "@makeplane/propel/components/tabs";
import { PageHead } from "@/components/core/page-title";
import { levelWords } from "@/teamos/components/structure/common";
import { StructureDepartments } from "@/teamos/components/structure/departments";
import { StructureLevels } from "@/teamos/components/structure/levels";
import { StructureLogs } from "@/teamos/components/structure/logs";
import { StructurePermissions } from "@/teamos/components/structure/permissions";
import { StructureRoles } from "@/teamos/components/structure/roles";
import type { TRolesView } from "@/teamos/components/structure/roles";
import { useTeamosStructure } from "@/teamos/hooks/use-teamos";

/** The parts of the structure, for whoever may edit the org chart; everyone else has the Roles part alone. */
const PARTS = [
  ["roles", "Roles"],
  ["levels", "Levels"],
  ["departments", "Departments"],
  ["permissions", "Permissions"],
  ["logs", "Logs"],
] as const;
type TPart = (typeof PARTS)[number][0];
const isPart = (value: string | null): value is TPart => PARTS.some(([part]) => part === value);

/**
 * /:workspaceSlug/teamos/structure: the company's roles, as reporting lines or a list. Whoever may edit the
 * org chart also has its levels, departments, permissions and the log of changes, as tabs, and changes them;
 * everyone else reads the Roles part alone. ?part= opens a tab (Roles when it is not one they have);
 * ?view=list shows the roles as a list.
 */
function StructurePage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const router = useRouter();
  const searchParams = useSearchParams();
  const asked = searchParams.get("part");
  const view: TRolesView = searchParams.get("view") === "list" ? "list" : "lines";
  const { getStructure, getError, fetchStructure } = useTeamosStructure();
  useSWR(slug ? `TEAMOS_STRUCTURE_${slug}` : null, () => fetchStructure(slug), {
    revalidateIfStale: false,
    revalidateOnFocus: false,
  });
  const structure = getStructure(slug);
  const words = levelWords(structure?.terms);
  const error = getError(slug);
  // An editor with an empty structure starts where it starts: the levels.
  const empty = structure && !structure.levels.length && !structure.roles.length;
  const part: TPart = structure?.can_edit && isPart(asked) ? asked : structure?.can_edit && empty ? "levels" : "roles";
  const open = (next: { part?: TPart; view?: TRolesView }) => {
    const query = new URLSearchParams();
    if ((next.part ?? part) !== "roles") query.set("part", next.part ?? part);
    if ((next.view ?? view) === "list") query.set("view", "list");
    const text = query.toString();
    router.push(`/${slug}/teamos/structure/${text ? `?${text}` : ""}`);
  };
  const roles = structure && (
    <StructureRoles workspaceSlug={slug} structure={structure} view={view} onView={(next) => open({ view: next })} />
  );

  return (
    <>
      <PageHead title="Org structure" />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <div className="flex flex-col gap-2">
          <h1 className="text-h4-semibold text-primary">Org structure</h1>
          <p className="max-w-2xl text-body-sm-regular text-secondary">
            The company&apos;s roles, each under the role it reports to. People hold roles; the org chart follows from
            who reports to whom.
          </p>
        </div>
        {!structure && error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            The structure could not be read: {error.message}
          </p>
        )}
        {!structure && !error && <p className="text-body-sm-regular text-tertiary">Reading the structure…</p>}
        {structure && (
          <>
            {!structure.can_edit && (
              <p className="max-w-2xl rounded-md border border-subtle bg-layer-1 px-3 py-2 text-body-sm-regular text-secondary">
                {structure.edit_refusal} You can read the roles; someone whose role may edit the org chart, or a
                workspace admin, keeps the levels, departments and permissions and changes them.
              </p>
            )}
            {!structure.can_edit && <div className="flex flex-col gap-3">{roles}</div>}
            {structure.can_edit && (
              <Tabs
                variant="underline"
                value={part}
                onValueChange={(value) => {
                  if (typeof value === "string" && isPart(value)) open({ part: value });
                }}
              >
                <TabsList>
                  {PARTS.map(([value, label]) => (
                    <Tab key={value} value={value} label={value === "levels" ? words.Levels : label} />
                  ))}
                </TabsList>
                <TabsPanel value="roles">
                  <div className="pt-4">{roles}</div>
                </TabsPanel>
                <TabsPanel value="levels">
                  <div className="pt-4">
                    <StructureLevels workspaceSlug={slug} structure={structure} />
                  </div>
                </TabsPanel>
                <TabsPanel value="departments">
                  <div className="pt-4">
                    <StructureDepartments workspaceSlug={slug} structure={structure} />
                  </div>
                </TabsPanel>
                <TabsPanel value="permissions">
                  <div className="pt-4">
                    <StructurePermissions workspaceSlug={slug} structure={structure} />
                  </div>
                </TabsPanel>
                <TabsPanel value="logs">
                  <div className="pt-4">{part === "logs" && <StructureLogs workspaceSlug={slug} />}</div>
                </TabsPanel>
              </Tabs>
            )}
          </>
        )}
      </div>
    </>
  );
}

export default observer(StructurePage);
