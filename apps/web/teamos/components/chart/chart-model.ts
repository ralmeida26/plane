/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { sortBy } from "lodash-es";
import type { TTeamosChart, TTeamosChartCard, TTeamosChartDepartment } from "@/teamos/types";

/** A level's place on the ladder; a person whose level has no rank comes last. */
const rankOf = (p: TTeamosChartCard) => p.level.rank ?? Number.POSITIVE_INFINITY;

/**
 * The chart of today as My chart walks it: who reports to whom, how far up and down it goes, and where a
 * department starts. Rebuilt from test-plane's static/org.html (managersAbove, depthBelow, topPerson,
 * startsDept).
 */
export class ChartModel {
  readonly byId: Map<string, TTeamosChartCard>;
  readonly departments: Map<string, TTeamosChartDepartment>;
  private readonly reports = new Map<string, TTeamosChartCard[]>();

  constructor(readonly chart: TTeamosChart) {
    this.byId = new Map(chart.people.map((p) => [p.id, p]));
    this.departments = new Map(chart.departments.map((d) => [d.id, d]));
    // The answer lists people by name, so each manager's reports are in that order.
    for (const person of chart.people) {
      if (person.manager_id && this.byId.has(person.manager_id)) {
        const list = this.reports.get(person.manager_id) ?? [];
        list.push(person);
        this.reports.set(person.manager_id, list);
      }
    }
  }

  reportsOf(id: string): TTeamosChartCard[] {
    return this.reports.get(id) ?? [];
  }

  /** Their managers, nearest first. */
  managersAbove(id: string): TTeamosChartCard[] {
    const out: TTeamosChartCard[] = [];
    const seen = new Set([id]);
    let person = this.byId.get(id);
    while (person?.manager_id && this.byId.has(person.manager_id) && !seen.has(person.manager_id)) {
      person = this.byId.get(person.manager_id)!;
      seen.add(person.id);
      out.push(person);
    }
    return out;
  }

  /** How many levels of reports are under them. */
  depthBelow(id: string, seen = new Set<string>()): number {
    if (seen.has(id)) return 0;
    seen.add(id);
    const below = this.reportsOf(id);
    return below.length ? 1 + Math.max(...below.map((p) => this.depthBelow(p.id, seen))) : 0;
  }

  /** The top of the chart: of those who report to nobody, the one on the highest level. */
  top(): TTeamosChartCard | null {
    const tops = this.chart.people.filter((p) => !p.manager_id || !this.byId.has(p.manager_id));
    return sortBy(tops, rankOf)[0] ?? this.chart.people[0] ?? null;
  }

  /**
   * The department that starts at this person in the tree: theirs, when it is not their manager's. The top
   * of the chart has no manager, so no department starts there.
   */
  startsDepartment(person: TTeamosChartCard): TTeamosChartDepartment | null {
    const manager = person.manager_id ? this.byId.get(person.manager_id) : undefined;
    if (!manager || !person.department || person.department.id === manager.department?.id) return null;
    return this.departments.get(person.department.id) ?? null;
  }
}
