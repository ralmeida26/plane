/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { layout, route } from "@react-router/dev/routes";
import type { RouteConfigEntry } from "@react-router/dev/routes";

/**
 * The TeamOS pages, as routes of Plane's web app. app/routes/extended.ts, which Plane ships as an empty
 * list, hands them to Plane's route config, so Plane's own app/routes/core.ts stays as Plane ships it.
 *
 * Plane merges a route of this list with one of its own that names the same file (mergeRoutes() in
 * app/routes/helper.ts). So naming Plane's layouts below puts our pages inside them: the same sign-in
 * check, the same workspace, the same sidebar, as Plane's own workspace pages.
 *
 * File names are read from Plane's app/ folder, as React Router reads every route file.
 */
const PLANE_APP = "./(all)/layout.tsx";
const PLANE_WORKSPACE = "./(all)/[workspaceSlug]/layout.tsx";
const PLANE_WORKSPACE_PAGES = "./(all)/[workspaceSlug]/(projects)/layout.tsx";
const PLANE_SETTINGS = "./(all)/[workspaceSlug]/(settings)/layout.tsx";
const PLANE_PROJECT_SETTINGS = "./(all)/[workspaceSlug]/(settings)/settings/projects/layout.tsx";
const PLANE_ONE_PROJECT_SETTINGS = "./(all)/[workspaceSlug]/(settings)/settings/projects/[projectId]/layout.tsx";
const OURS = "../teamos/app";

export const teamosRoutes: RouteConfigEntry[] = [
  layout(PLANE_APP, [
    layout(PLANE_WORKSPACE, [
      layout(PLANE_WORKSPACE_PAGES, [
        layout(`${OURS}/layout.tsx`, [
          route(":workspaceSlug/teamos", `${OURS}/page.tsx`),
          route(":workspaceSlug/teamos/chart", `${OURS}/chart/page.tsx`),
          route(":workspaceSlug/teamos/people", `${OURS}/people/page.tsx`),
          route(":workspaceSlug/teamos/people/:personId", `${OURS}/people/profile.tsx`),
          route(":workspaceSlug/teamos/structure", `${OURS}/structure/page.tsx`),
          route(":workspaceSlug/teamos/tasks", `${OURS}/tasks/page.tsx`),
          route(":workspaceSlug/teamos/notifications", `${OURS}/notifications/page.tsx`),
          route(":workspaceSlug/teamos/dashboards", `${OURS}/dashboards/page.tsx`),
          route(":workspaceSlug/teamos/dashboards/:dashboardId", `${OURS}/dashboards/dashboard.tsx`),
          route(":workspaceSlug/teamos/admin", `${OURS}/admin/page.tsx`),
        ]),
      ]),
      // In Plane's project settings, beside its own pages: the project's work item templates and inbound webhooks.
      layout(PLANE_SETTINGS, [
        layout(PLANE_PROJECT_SETTINGS, [
          layout(PLANE_ONE_PROJECT_SETTINGS, [
            route(":workspaceSlug/settings/projects/:projectId/templates", `${OURS}/templates/page.tsx`),
            route(":workspaceSlug/settings/projects/:projectId/hooks", `${OURS}/hooks/page.tsx`),
            route(":workspaceSlug/settings/projects/:projectId/hooks/:hookId", `${OURS}/hooks/hook.tsx`),
          ]),
        ]),
      ]),
    ]),
  ]),
];
