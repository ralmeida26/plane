/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useParams, usePathname } from "next/navigation";
import { BuildingOutline } from "@makeplane/propel/icons";
import { Breadcrumbs } from "@plane/blocks/breadcrumb";
import { Header } from "@plane/blocks/layout";
import { BreadcrumbLink } from "@/components/common/breadcrumb-link";

/** The TeamOS pages under the home, by their address inside the workspace, as the breadcrumb names them. */
const PAGES: Record<string, string> = { structure: "Org structure" };

/** The header above every TeamOS page, built as Plane builds its own workspace page headers. */
export function TeamosHeader() {
  const { workspaceSlug } = useParams();
  const pathname = usePathname();
  const page = PAGES[pathname.split("/teamos/")[1]?.split("/")[0] ?? ""];
  return (
    <Header>
      <Header.LeftItem>
        <div className="flex items-center gap-2.5">
          <Breadcrumbs>
            <Breadcrumbs.Item
              component={
                <BreadcrumbLink
                  label="TeamOS"
                  href={page ? `/${workspaceSlug?.toString()}/teamos/` : undefined}
                  icon={<BuildingOutline className="size-4 text-tertiary" />}
                />
              }
            />
            {page && <Breadcrumbs.Item component={<BreadcrumbLink label={page} isLast />} />}
          </Breadcrumbs>
        </div>
      </Header.LeftItem>
    </Header>
  );
}
