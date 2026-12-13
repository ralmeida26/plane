/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * What God mode's setup form says when it was sent back (apps/api/plane/teamos/instance_setup.py). The server sends
 * only a code, `teamos_refusal`, so a link cannot put words of its own on this page. The words name no setting and no
 * address: the person at the form cannot change either. A setting that is not an address is in the api's log.
 */
const CODES = new Set(["not_admin_email", "bad_admin_email"]);
const INVALID_ADDRESS = "Invalid address. Please contact your admin.";

/** The words for the code in the address, or undefined. */
export const setupRefusal = (code: string | null | undefined): string | undefined =>
  code && CODES.has(code) ? INVALID_ADDRESS : undefined;
