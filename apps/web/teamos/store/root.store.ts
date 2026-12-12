/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { ITeamosAccessStore } from "./access.store";
import { TeamosAccessStore } from "./access.store";

/**
 * The TeamOS stores, one field of Plane's root store (store/root.store.ts, marked lines): Plane makes
 * them when it starts and makes them again on sign-out, as it does its own. Each feature adds its store.
 */
export class TeamosRootStore {
  access: ITeamosAccessStore;

  constructor() {
    this.access = new TeamosAccessStore();
  }
}
