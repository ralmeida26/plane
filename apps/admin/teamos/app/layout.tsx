/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { Outlet } from "react-router";
import { PageError } from "@/teamos/components/page-error";

/** The layout of every TeamOS page in God mode, inside God mode's own: the page, or why it failed. */
export default function TeamosAdminLayout() {
  return <Outlet />;
}

export function ErrorBoundary({ error }: { error: unknown }) {
  return <PageError error={error} />;
}
