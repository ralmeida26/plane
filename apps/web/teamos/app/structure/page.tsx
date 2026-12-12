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
import { StructureDepartments } from "@/teamos/components/structure/departments";
import { StructureLevels } from "@/teamos/components/structure/levels";
import { StructurePermissions } from "@/teamos/components/structure/permissions";
import { StructureRoles } from "@/teamos/components/structure/roles";
import { useTeamosStructure } from "@/teamos/hooks/use-teamos";

const PARTS = [
  ["levels", "Levels"],
  ["departments", "Departments"],
  ["roles", "Roles"],
  ["permissions", "Permissions"],
] as const;
type TPart = (typeof PARTS)[number][0];
const isPart = (value: string | null): value is TPart => PARTS.some(([part]) => part === value);

/**
 * /:workspaceSlug/teamos/structure: the company's levels, departments and roles, and what each may do.
 * Every member reads it; whoever may edit the org chart changes it. ?part= opens one of its tabs.
 */
function StructurePage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const router = useRouter();
  const searchParams = useSearchParams();
  const asked = searchParams.get("part");
  const part: TPart = isPart(asked) ? asked : "levels";
  const { getStructure, getError, fetchStructure } = useTeamosStructure();
  useSWR(slug ? `TEAMOS_STRUCTURE_${slug}` : null, () => fetchStructure(slug), {
    revalidateIfStale: false,
    revalidateOnFocus: false,
  });
  const structure = getStructure(slug);
  const error = getError(slug);

  return (
    <>
      <PageHead title="Org structure" />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <div className="flex flex-col gap-2">
          <h1 className="text-h4-semibold text-primary">Org structure</h1>
          <p className="max-w-2xl text-body-sm-regular text-secondary">
            The company&apos;s levels, departments and roles, and what each may do. People hold roles; the org chart
            follows from who reports to whom.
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
                {structure.edit_refusal} You can read the structure; someone whose role may edit the org chart, or a
                workspace admin, can change it.
              </p>
            )}
            <Tabs
              variant="underline"
              value={part}
              onValueChange={(value) => {
                if (typeof value === "string" && isPart(value)) router.push(`/${slug}/teamos/structure/?part=${value}`);
              }}
            >
              <TabsList>
                {PARTS.map(([value, label]) => (
                  <Tab key={value} value={value} label={label} />
                ))}
              </TabsList>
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
              <TabsPanel value="roles">
                <div className="pt-4">
                  <StructureRoles workspaceSlug={slug} structure={structure} />
                </div>
              </TabsPanel>
              <TabsPanel value="permissions">
                <div className="pt-4">
                  <StructurePermissions workspaceSlug={slug} structure={structure} />
                </div>
              </TabsPanel>
            </Tabs>
          </>
        )}
      </div>
    </>
  );
}

export default observer(StructurePage);
