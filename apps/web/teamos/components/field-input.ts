/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/** The HTML input type for a company field's type: a datetime field takes the workspace's local time, as
 * YYYY-MM-DDTHH:MM, which the API reads in the workspace's time zone (apps/api/plane/teamos/field_values.py). */
export function inputType(fieldType: string): "number" | "date" | "datetime-local" | "text" {
  if (fieldType === "number") return "number";
  if (fieldType === "date") return "date";
  if (fieldType === "datetime") return "datetime-local";
  return "text";
}
