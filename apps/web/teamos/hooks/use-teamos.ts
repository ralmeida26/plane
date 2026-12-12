/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useContext } from "react";
import { StoreContext } from "@/lib/store-context";
import type { ITeamosAccessStore } from "@/teamos/store/access.store";
import type { ITeamosAuditStore } from "@/teamos/store/audit.store";
import type { ITeamosPeopleStore } from "@/teamos/store/people.store";
import type { ITeamosStructureStore } from "@/teamos/store/structure.store";

/** What the signed-in person may do in each workspace, from Plane's root store. */
export const useTeamosAccess = (): ITeamosAccessStore => {
  const context = useContext(StoreContext);
  if (context === undefined) throw new Error("useTeamosAccess must be used within StoreProvider");
  return context.teamos.access;
};

/** The levels, departments and roles of each workspace, from Plane's root store. */
export const useTeamosStructure = (): ITeamosStructureStore => {
  const context = useContext(StoreContext);
  if (context === undefined) throw new Error("useTeamosStructure must be used within StoreProvider");
  return context.teamos.structure;
};

/** The people of each workspace's chart, and their profiles, from Plane's root store. */
export const useTeamosPeople = (): ITeamosPeopleStore => {
  const context = useContext(StoreContext);
  if (context === undefined) throw new Error("useTeamosPeople must be used within StoreProvider");
  return context.teamos.people;
};

/** The changes to each workspace's chart (Structure › Logs), from Plane's root store. */
export const useTeamosAudit = (): ITeamosAuditStore => {
  const context = useContext(StoreContext);
  if (context === undefined) throw new Error("useTeamosAudit must be used within StoreProvider");
  return context.teamos.audit;
};
