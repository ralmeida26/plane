/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type {
  TTeamosDeliveries,
  TTeamosDeliveryDetail,
  TTeamosDeliveryResult,
  TTeamosHook,
  TTeamosHookInput,
  TTeamosHookPullResult,
  TTeamosHooks,
  TTeamosHookWithSecret,
} from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** A project's inbound webhooks and their delivery log (apps/api/plane/teamos/intake_hooks.py). */
export class TeamosHooksService extends TeamosAPIService {
  private base(workspaceSlug: string, projectId: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/projects/${projectId}/hooks/`;
  }

  async list(workspaceSlug: string, projectId: string): Promise<TTeamosHooks> {
    return this.read<TTeamosHooks>(this.base(workspaceSlug, projectId));
  }

  async add(workspaceSlug: string, projectId: string, hook: TTeamosHookInput): Promise<TTeamosHookWithSecret> {
    return this.send<TTeamosHookWithSecret>("post", this.base(workspaceSlug, projectId), hook);
  }

  async change(
    workspaceSlug: string,
    projectId: string,
    hookId: string,
    hook: TTeamosHookInput
  ): Promise<{ hook: TTeamosHook }> {
    return this.send<{ hook: TTeamosHook }>("patch", `${this.base(workspaceSlug, projectId)}${hookId}/`, hook);
  }

  async newSecret(workspaceSlug: string, projectId: string, hookId: string): Promise<TTeamosHookWithSecret> {
    return this.send<TTeamosHookWithSecret>("post", `${this.base(workspaceSlug, projectId)}${hookId}/secret/`);
  }

  /** Pull the hook's source now (apps/api/plane/teamos/intake_pull.py). */
  async pull(workspaceSlug: string, projectId: string, hookId: string): Promise<TTeamosHookPullResult> {
    return this.send<TTeamosHookPullResult>("post", `${this.base(workspaceSlug, projectId)}${hookId}/pull/`);
  }

  async remove(
    workspaceSlug: string,
    projectId: string,
    hookId: string
  ): Promise<{ removed: string; message: string }> {
    return this.send<{ removed: string; message: string }>(
      "delete",
      `${this.base(workspaceSlug, projectId)}${hookId}/`
    );
  }

  async deliveries(
    workspaceSlug: string,
    projectId: string,
    hookId: string,
    query: { result?: TTeamosDeliveryResult; before?: string; limit?: number }
  ): Promise<TTeamosDeliveries> {
    const params = new URLSearchParams();
    if (query.result) params.set("result", query.result);
    if (query.before) params.set("before", query.before);
    if (query.limit) params.set("limit", String(query.limit));
    const search = params.toString();
    return this.read<TTeamosDeliveries>(
      `${this.base(workspaceSlug, projectId)}${hookId}/deliveries/${search ? `?${search}` : ""}`
    );
  }

  async delivery(
    workspaceSlug: string,
    projectId: string,
    hookId: string,
    deliveryId: string
  ): Promise<TTeamosDeliveryDetail> {
    return this.read<TTeamosDeliveryDetail>(
      `${this.base(workspaceSlug, projectId)}${hookId}/deliveries/${deliveryId}/`
    );
  }
}
