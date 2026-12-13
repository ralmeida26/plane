/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { renderFormattedDate } from "@plane/utils";

/** Plane's state groups, as its own pages name them. */
export const GROUP_LABELS: Record<string, string> = {
  backlog: "Backlog",
  unstarted: "Todo",
  started: "In progress",
  completed: "Done",
  cancelled: "Cancelled",
};

export const PRIORITY_LABELS: Record<string, string> = {
  urgent: "Urgent",
  high: "High",
  medium: "Medium",
  low: "Low",
  none: "None",
};

export const day = (date: string | null | undefined) => (date ? (renderFormattedDate(date) ?? date) : "—");

export const plural = (count: number, one: string, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;
