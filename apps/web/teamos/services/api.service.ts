/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { isAxiosError } from "axios";
import { API_BASE_URL } from "@plane/constants";
import { APIService } from "@/services/api.service";
import type { TTeamosErrorBody } from "@/teamos/types";

/**
 * A refusal or failure of our API, with its real reason as the message: what the server said (the error
 * shape of apps/api/plane/teamos/errors.py), or why there was no answer. A page shows the message as it is.
 */
export class TeamosApiError extends Error {
  /** The HTTP status, or undefined when no answer came. */
  status: number | undefined;
  /** Our error code ("not_allowed", "invalid", …), "no_answer" or "unexpected". */
  code: string;
  /** For a refused form: the reason for each field. */
  fields: Record<string, string> | undefined;
  /** For a broken database rule: the rule's name. */
  rule: string | undefined;
  /** Over the open task limit: asked again with confirm: true, it goes ahead. */
  needsConfirm: boolean;
  /** Moving a deadline: asked again with a reason, it goes ahead. */
  needsReason: boolean;

  constructor(message: string, code: string, status?: number, body?: Partial<TTeamosErrorBody>) {
    super(message);
    this.name = "TeamosApiError";
    this.code = code;
    this.status = status;
    this.fields = body?.fields;
    this.rule = body?.rule;
    this.needsConfirm = body?.needs_confirm === true;
    this.needsReason = body?.needs_reason === true;
  }
}

const isErrorBody = (data: unknown): data is TTeamosErrorBody =>
  !!data && typeof data === "object" && typeof (data as { error?: unknown }).error === "string";

/** Turns what axios threw into a TeamosApiError with the real reason. */
export function toTeamosError(error: unknown): TeamosApiError {
  if (error instanceof TeamosApiError) return error;
  if (isAxiosError(error)) {
    const response = error.response;
    if (!response) return new TeamosApiError(`TeamOS could not be reached: ${error.message}.`, "no_answer");
    if (isErrorBody(response.data)) {
      return new TeamosApiError(response.data.error, response.data.code, response.status, response.data);
    }
    const said = response.statusText ? ` ${response.statusText}` : "";
    return new TeamosApiError(
      `The server answered ${response.status}${said}, without a reason.`,
      "unexpected",
      response.status
    );
  }
  return new TeamosApiError(error instanceof Error ? error.message : String(error), "unexpected");
}

/**
 * The base of every TeamOS service: Plane's APIService (the same address, cookies and sign-in redirect as
 * Plane's own services), with every failure turned into a TeamosApiError.
 */
export abstract class TeamosAPIService extends APIService {
  constructor() {
    super(API_BASE_URL);
  }

  protected async read<T>(url: string, params: Record<string, unknown> = {}): Promise<T> {
    try {
      const response = await this.get(url, { params });
      return response.data as T;
    } catch (error) {
      throw toTeamosError(error);
    }
  }

  /** A change: POST, PUT, PATCH or DELETE with a JSON body; the answer, or a TeamosApiError with the reason. */
  protected async send<T>(method: "post" | "put" | "patch" | "delete", url: string, data: object = {}): Promise<T> {
    try {
      const response = method === "delete" ? await this.delete(url, data) : await this[method](url, data);
      return response.data as T;
    } catch (error) {
      throw toTeamosError(error);
    }
  }
}
