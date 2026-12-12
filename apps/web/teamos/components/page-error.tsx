/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { isRouteErrorResponse } from "react-router";
import { Button } from "@makeplane/propel/components/button";
import { EmptyStateDetailed } from "@plane/blocks/empty-state";

/** The reason a page failed, in words: what the server said, or the error's own message. */
export function reasonOf(error: unknown): string {
  if (isRouteErrorResponse(error)) {
    const data: unknown = error.data;
    const said = data && typeof data === "object" && "error" in data ? data.error : data;
    const words = typeof said === "string" && said ? said : error.statusText;
    return words ? `${error.status}: ${words}` : String(error.status);
  }
  if (error instanceof Error && error.message) return error.message;
  return typeof error === "string" && error ? error : "No reason was given.";
}

/**
 * What a TeamOS page shows when it fails: the real reason, inside Plane's own sidebar and header, so
 * the person can still go elsewhere. Plane's own error page takes the whole window and gives no reason.
 */
export function PageError({ error }: { error: unknown }) {
  return (
    <div className="size-full px-6">
      <EmptyStateDetailed
        align="center"
        assetKey="server-error"
        assetClassName="size-40"
        title="This page could not be shown"
        description={reasonOf(error)}
        customButton={
          <Button variant="primary" size="lg" stretch="auto" label="Reload" onClick={() => window.location.reload()} />
        }
      />
    </div>
  );
}
