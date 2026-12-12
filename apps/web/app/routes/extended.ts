/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { RouteConfigEntry } from "@react-router/dev/routes";
import { teamosRoutes } from "../../teamos/routes"; // TEAMOS: the TeamOS pages (apps/web/teamos/routes.ts)

export const extendedRoutes: RouteConfigEntry[] = [...teamosRoutes]; // TEAMOS: the TeamOS pages
