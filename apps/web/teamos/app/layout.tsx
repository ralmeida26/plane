/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { Outlet } from "react-router";
import { AppHeader } from "@/components/core/app-header";
import { ContentWrapper } from "@/components/core/content-wrapper";
import { PageError } from "@/teamos/components/page-error";
import { TeamosHeader } from "./header";

/**
 * Every TeamOS page sits in this layout, which sits in Plane's workspace layout (teamos/routes.ts): Plane
 * checks the sign-in and the workspace, and draws the sidebar; this draws the header and the page.
 */
export default function TeamosLayout() {
  return (
    <>
      <AppHeader header={<TeamosHeader />} />
      <ContentWrapper>
        <Outlet />
      </ContentWrapper>
    </>
  );
}

/** A TeamOS page that fails shows its reason here, in place of the page, under Plane's sidebar. */
export function ErrorBoundary({ error }: { error: unknown }) {
  return (
    <>
      <AppHeader header={<TeamosHeader />} />
      <ContentWrapper>
        <PageError error={error} />
      </ContentWrapper>
    </>
  );
}
