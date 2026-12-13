/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { setToast } from "@plane/blocks/toast";

/**
 * The reason the server gave for refusing a change of a work item, as Plane's services throw it (the answer's body,
 * {"error": "…"}): a survey job's "no priority", say (plane/teamos/surveys.py). The fallback, Plane's own words,
 * when there is none. Marked lines in Plane's work item views use it, so a refusal shows its real reason.
 */
export function serverReason(error: unknown, fallback: string): string {
  const said = error && typeof error === "object" ? (error as { error?: unknown }).error : undefined;
  return typeof said === "string" && said.trim() ? said : fallback;
}

/** A toast with the server's reason for a refused change, where Plane's view showed none. */
export function showRefusal(error: unknown, title = "Not saved") {
  setToast({ type: "error", title, message: serverReason(error, "The work item was not changed.") });
}
