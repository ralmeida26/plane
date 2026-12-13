/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { MembersOutline } from "@makeplane/propel/icons";
import type { TSidebarMenuItem } from "@/hooks/use-sidebar-menu/types";

/** Our entries in God mode's menu, after its own (hooks/use-sidebar-menu/index.ts, marked). */
export const TEAMOS_SIDEBAR_MENU_LINKS: TSidebarMenuItem[] = [
  {
    Icon: MembersOutline,
    name: "People",
    description: "Invite someone and place them in the org chart.",
    href: "/people/",
  },
];

/** What God mode's header calls each address segment of ours (components/common/header/extended.ts, marked). */
export const TEAMOS_HEADER_SEGMENT_LABELS: Record<string, string> = {
  people: "People",
};
