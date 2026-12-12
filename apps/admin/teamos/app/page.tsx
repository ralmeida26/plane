/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { MetaFunction } from "react-router";
import { PageWrapper } from "@/components/common/page-wrapper";
import { WorkspaceLimitSetting } from "@/teamos/components/workspace-limit-setting";

/** /god-mode/teamos/: the settings of TeamOS for this installation (each feature adds its own): Workspaces. */
export default function TeamosSettingsPage() {
  return (
    <PageWrapper header={{ title: "TeamOS", description: "Settings of TeamOS for this installation." }}>
      <WorkspaceLimitSetting />
    </PageWrapper>
  );
}

export const meta: MetaFunction = () => [{ title: "TeamOS Settings - God Mode" }];
