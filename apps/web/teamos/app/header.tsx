/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { observer } from "mobx-react";
import { useParams, usePathname } from "next/navigation";
import { BuildingOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { Header } from "@plane/blocks/layout";
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";
import { useTeamosPeople } from "@/teamos/hooks/use-teamos";

/** The TeamOS pages under the home, by their address inside the workspace, as the breadcrumb names them. */
const PAGES: Record<string, string> = {
  admin: "Admin",
  chart: "My chart",
  dashboards: "Dashboards",
  notifications: "Notifications",
  people: "People",
  structure: "Org structure",
  tasks: "Tasks",
};

/**
 * The header above every TeamOS page, built as Plane builds its own workspace page headers: TeamOS, the
 * page, and on a profile the person's name.
 */
export const TeamosHeader = observer(function TeamosHeader() {
  const { workspaceSlug, personId } = useParams();
  const pathname = usePathname();
  const { getProfile } = useTeamosPeople();
  const slug = workspaceSlug?.toString() ?? "";
  const part = pathname.split("/teamos/")[1]?.split("/")[0] ?? "";
  const page = PAGES[part];
  const person = personId ? getProfile(personId.toString())?.person.full_name : undefined;
  return (
    <Header>
      <Header.LeftItem>
        <div className="flex items-center gap-2.5">
          <Breadcrumbs>
            <Breadcrumbs.Item
              component={
                <BreadcrumbLink
                  label="TeamOS"
                  href={page ? `/${slug}/teamos/` : undefined}
                  icon={<BuildingOutline className="size-4 text-tertiary" />}
                />
              }
            />
            {page && (
              <Breadcrumbs.Item
                component={
                  <BreadcrumbLink
                    label={page}
                    href={personId ? `/${slug}/teamos/${part}/` : undefined}
                    isLast={!personId}
                  />
                }
              />
            )}
            {personId && <Breadcrumbs.Item component={<BreadcrumbLink label={person ?? "…"} isLast />} />}
          </Breadcrumbs>
        </div>
      </Header.LeftItem>
    </Header>
  );
});
