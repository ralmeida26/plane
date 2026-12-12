/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { PageHead } from "@/components/core/page-title";

/** /:workspaceSlug/teamos: the TeamOS home page of a workspace. Each feature adds its page beside it. */
export default function TeamosHomePage() {
  return (
    <>
      <PageHead title="TeamOS" />
      <div className="flex size-full flex-col gap-2 overflow-y-auto p-6">
        <h1 className="text-18 font-medium text-primary">TeamOS</h1>
        <p className="max-w-xl text-13 text-secondary">
          The company pages of this workspace appear here as they are added: the org chart, tasks and tickets, the
          dashboard and the admin settings.
        </p>
      </div>
    </>
  );
}
