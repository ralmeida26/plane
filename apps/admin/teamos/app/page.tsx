/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { MetaFunction } from "react-router";
import { PageWrapper } from "@/components/common/page-wrapper";

/** /god-mode/teamos/: the settings of TeamOS for this installation. Each feature adds its settings here. */
export default function TeamosSettingsPage() {
  return (
    <PageWrapper header={{ title: "TeamOS", description: "Settings of TeamOS for this installation." }}>
      <p className="py-4 text-body-sm-regular text-secondary">
        The settings of TeamOS that belong to this whole installation appear here as they are added.
      </p>
    </PageWrapper>
  );
}

export const meta: MetaFunction = () => [{ title: "TeamOS Settings - God Mode" }];
