/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { BuildingOutline } from "@makeplane/propel/icons";
import type { TSidebarMenuItem } from "@/hooks/use-sidebar-menu/types";

/** Our entries in God mode's menu, after its own (hooks/use-sidebar-menu/index.ts, marked). */
export const TEAMOS_SIDEBAR_MENU_LINKS: TSidebarMenuItem[] = [
  {
    Icon: BuildingOutline,
    name: "TeamOS",
    description: "Settings of TeamOS for this installation.",
    href: "/teamos/",
  },
];

/** What God mode's header calls each address segment of ours (components/common/header/extended.ts, marked). */
export const TEAMOS_HEADER_SEGMENT_LABELS: Record<string, string> = {
  teamos: "TeamOS",
};
