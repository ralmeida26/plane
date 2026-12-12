/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useContext } from "react";
import { StoreContext } from "@/lib/store-context";
import type { ITeamosAccessStore } from "@/teamos/store/access.store";

/** What the signed-in person may do in each workspace, from Plane's root store. */
export const useTeamosAccess = (): ITeamosAccessStore => {
  const context = useContext(StoreContext);
  if (context === undefined) throw new Error("useTeamosAccess must be used within StoreProvider");
  return context.teamos.access;
};
