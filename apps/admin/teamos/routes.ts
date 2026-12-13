/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { layout, route } from "@react-router/dev/routes";
import type { RouteConfigEntry } from "@react-router/dev/routes";

/** Route files are named from God mode's app/ folder, where React Router reads them. */
const OURS = "../teamos/app";

/**
 * Our God mode pages. One marked line in God mode's app/routes.ts puts them inside its dashboard layout,
 * beside its own settings pages, so they get its sign-in check, sidebar and header.
 */
export const teamosAdminRoutes: RouteConfigEntry[] = [
  layout(`${OURS}/layout.tsx`, [route("people", `${OURS}/people/page.tsx`)]),
];
