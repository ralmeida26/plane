/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { ReactNode } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import { useParams, usePathname } from "next/navigation";
import useSWR from "swr";
import { ListItem, ListItemLabel } from "@makeplane/propel/components/list";
import { ListItemLink } from "@makeplane/propel/elements/list";
import {
  AutoReminderOutline,
  BuildingOutline,
  CheckSquareOutline,
  DashboardsOutline,
  HierarchyOutline,
  MembersOutline,
  ShieldOutline,
  WorkgraphOutline,
} from "@makeplane/propel/icons";
import { EUserPermissionsLevel } from "@plane/constants";
import { EUserWorkspaceRoles } from "@plane/types";
import { joinUrlPath } from "@plane/utils";
import { useAppTheme } from "@/hooks/store/use-app-theme";
import { useUserPermissions } from "@/hooks/store/user";
import { useTeamosAccess } from "@/teamos/hooks/use-teamos";
import { notificationsService, unreadKey } from "@/teamos/services/notifications.service";
import type { TTeamosPermission } from "@/teamos/types";

type TeamosSidebarItem = {
  key: string;
  label: string;
  /** The page's address inside the workspace, as Plane writes its own: "/teamos/". */
  href: string;
  /** Plane's workspace roles that see the item. The page itself checks again what each person may do. */
  access: EUserWorkspaceRoles[];
  icon: ReactNode;
  /** Whether the item is the current page: this page alone, or this page and the pages under it. */
  exact: boolean;
  /** A TeamOS permission the person needs too (an admin of the workspace has every one). */
  permission?: TTeamosPermission;
};

const EVERYONE = [EUserWorkspaceRoles.ADMIN, EUserWorkspaceRoles.MEMBER, EUserWorkspaceRoles.GUEST];

/** The TeamOS pages in Plane's sidebar, in this order, after Plane's own. Each feature adds its page here. */
export const TEAMOS_SIDEBAR_ITEMS: TeamosSidebarItem[] = [
  {
    key: "teamos",
    label: "TeamOS",
    href: "/teamos/",
    access: EVERYONE,
    icon: <BuildingOutline className="size-4 flex-shrink-0" />,
    exact: true,
  },
  {
    key: "teamos-tasks",
    label: "Tasks",
    href: "/teamos/tasks/",
    access: EVERYONE,
    icon: <CheckSquareOutline className="size-4 flex-shrink-0" />,
    exact: false,
  },
  {
    key: "teamos-notifications",
    label: "Notifications",
    href: "/teamos/notifications/",
    access: EVERYONE,
    icon: <AutoReminderOutline className="size-4 flex-shrink-0" />,
    exact: false,
  },
  {
    key: "teamos-dashboards",
    label: "Dashboards",
    href: "/teamos/dashboards/",
    access: EVERYONE,
    icon: <DashboardsOutline className="size-4 flex-shrink-0" />,
    exact: false,
  },
  {
    key: "teamos-chart",
    label: "My chart",
    href: "/teamos/chart/",
    access: EVERYONE,
    icon: <WorkgraphOutline className="size-4 flex-shrink-0" />,
    exact: false,
  },
  {
    key: "teamos-people",
    label: "People",
    href: "/teamos/people/",
    access: EVERYONE,
    icon: <MembersOutline className="size-4 flex-shrink-0" />,
    exact: false,
  },
  {
    key: "teamos-structure",
    label: "Org structure",
    href: "/teamos/structure/",
    access: EVERYONE,
    icon: <HierarchyOutline className="size-4 flex-shrink-0" />,
    exact: false,
  },
  {
    key: "teamos-admin",
    label: "Admin",
    href: "/teamos/admin/",
    access: [EUserWorkspaceRoles.ADMIN, EUserWorkspaceRoles.MEMBER],
    icon: <ShieldOutline className="size-4 flex-shrink-0" />,
    exact: false,
    permission: "can_edit_chart",
  },
];

const trimmed = (path: string) => path.replace(/\/+$/, "");

export function isCurrent(item: TeamosSidebarItem, pathname: string, href: string): boolean {
  const here = trimmed(pathname);
  const page = trimmed(href);
  return item.exact ? here === page : here === page || here.startsWith(`${page}/`);
}

/**
 * The TeamOS items of Plane's sidebar menu, drawn with the same list components and the same click
 * behaviour as Plane's own items (SidebarItemBase), so the menu reads as one. One marked line in
 * Plane's components/workspace/sidebar/sidebar-menu-items.tsx renders it.
 */
export const TeamosSidebarItems = observer(function TeamosSidebarItems() {
  const pathname = usePathname();
  const { workspaceSlug } = useParams();
  const { allowPermissions } = useUserPermissions();
  const { toggleSidebar, isExtendedSidebarOpened, toggleExtendedSidebar } = useAppTheme();
  const slug = workspaceSlug?.toString() || "";
  const { can, fetchAccess } = useTeamosAccess();
  useSWR(slug ? `TEAMOS_ACCESS_${slug}` : null, () => fetchAccess(slug), {
    revalidateIfStale: false,
    revalidateOnFocus: false,
    shouldRetryOnError: false,
  });
  // The unread count beside "Notifications", read again each minute and whenever the window comes back.
  const { data: unread } = useSWR(
    slug ? unreadKey(slug) : null,
    () => notificationsService.inbox(slug, { unread: true, limit: 1 }).then((answer) => answer.unread),
    { refreshInterval: 60_000, shouldRetryOnError: false }
  );

  const handleLinkClick = () => {
    if (window.innerWidth < 768) toggleSidebar();
    if (isExtendedSidebarOpened) toggleExtendedSidebar(false);
  };

  return (
    <>
      {TEAMOS_SIDEBAR_ITEMS.filter(
        (item) =>
          allowPermissions(item.access, EUserPermissionsLevel.WORKSPACE, slug) &&
          (!item.permission || can(slug, item.permission))
      ).map((item) => {
        const href = joinUrlPath(slug, item.href);
        return (
          <ListItem key={item.key} density="comfortable">
            <ListItemLink
              href={href}
              render={<Link href={href} />}
              onClick={handleLinkClick}
              aria-current={isCurrent(item, pathname, href) ? "page" : undefined}
            >
              {item.icon}
              <ListItemLabel>{item.label}</ListItemLabel>
              {item.key === "teamos-notifications" && !!unread && (
                <span
                  aria-label={`${unread} unread`}
                  className="ml-auto rounded-full bg-accent-primary px-1.5 text-body-xs-medium text-on-color"
                >
                  {unread > 99 ? "99+" : unread}
                </span>
              )}
            </ListItemLink>
          </ListItem>
        );
      })}
    </>
  );
});
