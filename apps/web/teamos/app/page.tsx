/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useParams } from "next/navigation";
import { PageHead } from "@/components/core/page-title";
import { LatestNotifications } from "@/teamos/components/latest-notifications";
import { MyAccess } from "@/teamos/components/my-access";

/** /:workspaceSlug/teamos: the TeamOS home of a workspace. Each feature adds its page beside it. */
export default function TeamosHomePage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  return (
    <>
      <PageHead title="TeamOS" />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <div className="flex flex-col gap-2">
          <h1 className="text-h4-semibold text-primary">TeamOS</h1>
          <p className="max-w-xl text-body-sm-regular text-secondary">
            The company pages of this workspace appear here as they are added: the org chart, tasks and tickets, the
            dashboard and the admin settings.
          </p>
        </div>
        <section aria-label="Your notifications" className="flex max-w-2xl flex-col gap-2">
          <h2 className="text-body-md-medium text-primary">Your notifications</h2>
          {slug && <LatestNotifications workspaceSlug={slug} />}
        </section>
        <section className="flex max-w-2xl flex-col gap-2">
          <h2 className="text-body-md-medium text-primary">Your access in this workspace</h2>
          {slug && <MyAccess workspaceSlug={slug} />}
        </section>
      </div>
    </>
  );
}
