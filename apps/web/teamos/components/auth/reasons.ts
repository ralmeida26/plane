/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { ReactNode } from "react";
import { setToast } from "@plane/blocks/toast";

/**
 * The reasons Plane's sign-in, sign-up and invitation pages show, from what the server answered (its body, as
 * Plane's services throw it). Plane's pages map an answer to fixed words by its code: "Sign up disabled. Please
 * contact your administrator." for an address nobody invited, "This invitation link is not active anymore." for
 * an invitation past its 7 days. TeamOS's backend says why (plane/teamos/signup.py, invitations.py), in `error`;
 * marked lines in those pages show it. Plane's own refusals carry no `error` there, and keep Plane's words.
 */

const said = (error: unknown): string | undefined => {
  const text = error && typeof error === "object" ? (error as { error?: unknown }).error : undefined;
  return typeof text === "string" && text.trim() ? text : undefined;
};

/** The server's reason, or Plane's own words when it gave none. */
export function reasonOr<T extends ReactNode>(error: unknown, plane: T): string | T {
  return said(error) ?? plane;
}

/** Plane's answer for an invitation that does not exist (any more): removed, or replaced by "Resend invite". */
const NOT_FOUND = "The required object does not exist.";
export const INVITATION_GONE =
  "This invitation no longer exists: it was withdrawn, or sent again with a new link. Use the link in the latest " +
  "email you were sent, or ask an admin of the workspace to invite you again.";

/** Why an invitation link does not open: its expiry from the server, or, when it is gone, why it may be. */
export function invitationReason<T extends ReactNode>(error: unknown, plane: T): string | T {
  const text = said(error);
  if (text === NOT_FOUND) return INVITATION_GONE;
  return text ?? plane;
}

/** A toast with the server's reason for a refused answer to an invitation, where Plane's page said nothing. */
export function showInvitationRefusal(error: unknown, title: string) {
  setToast({ type: "error", title, message: invitationReason(error, "Please try again.") });
}
