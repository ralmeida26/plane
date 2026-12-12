/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { ReactNode } from "react";
import { sortBy } from "lodash-es";
import Link from "next/link";
import { cn } from "@plane/utils";
import { PersonAvatar } from "@/teamos/components/people/person-avatar";
import type { TTeamosChartCard, TTeamosChartDepartment } from "@/teamos/types";
import type { ChartModel } from "./chart-model";
import { TreeBranch, TreeItem, TreeRoot } from "./tree";

type TCardKind = "focus" | "above" | "below";

type TChartTreeProps = {
  workspaceSlug: string;
  model: ChartModel;
  /** The person the chart is centred on. */
  focus: TTeamosChartCard;
  /** How many levels of managers above them, and of reports below them, are shown. */
  up: number;
  down: number;
  meId: string | null;
  onCentre: (personId: string) => void;
};

/**
 * My chart's tree: drawn from the highest manager on screen, with everyone under them, `up` levels down to
 * the centred person and `down` more below them, as the view from the top of the chart would show it. A
 * department's own box stands over the people where it starts, its lead first.
 */
export function ChartTree({ workspaceSlug, model, focus, up, down, meId, onCentre }: TChartTreeProps) {
  const above = model.managersAbove(focus.id).slice(0, up);
  const top = above.at(-1) ?? focus;
  const onPath = new Set(above.map((p) => p.id));
  const kindOf = (p: TTeamosChartCard): TCardKind =>
    p.id === focus.id ? "focus" : onPath.has(p.id) ? "above" : "below";

  const card = (p: TTeamosChartCard) => (
    <PersonCard
      person={p}
      kind={kindOf(p)}
      isMe={p.id === meId}
      reports={model.reportsOf(p.id).length}
      profile={`/${workspaceSlug}/teamos/people/${p.id}/`}
      onCentre={() => onCentre(p.id)}
    />
  );

  const subtree = (p: TTeamosChartCard, depth: number, seen: Set<string>): ReactNode => {
    seen.add(p.id);
    const below = model.reportsOf(p.id).filter((c) => !seen.has(c.id));
    return (
      <TreeItem key={p.id} node={card(p)}>
        {depth > 0 && below.length > 0 && <TreeBranch>{reportItems(below, depth - 1, seen)}</TreeBranch>}
      </TreeItem>
    );
  };

  /** A manager's reports: those whose department starts there share its box; the others hang under the manager. */
  const reportItems = (below: TTeamosChartCard[], depth: number, seen: Set<string>): ReactNode[] => {
    const out: (ReactNode | { department: TTeamosChartDepartment; items: TTeamosChartCard[] })[] = [];
    const groups = new Map<string, { department: TTeamosChartDepartment; items: TTeamosChartCard[] }>();
    for (const p of below) {
      const department = model.startsDepartment(p);
      if (!department) {
        out.push(subtree(p, depth, seen));
        continue;
      }
      let group = groups.get(department.id);
      if (!group) {
        group = { department, items: [] };
        groups.set(department.id, group);
        out.push(group);
      }
      group.items.push(p);
    }
    return out.map((item) =>
      item && typeof item === "object" && "department" in item
        ? DepartmentBox(
            item.department,
            sortBy(item.items, (p) => (p.id === item.department.lead_person_id ? 0 : 1)).map((p) =>
              subtree(p, depth, seen)
            )
          )
        : item
    );
  };

  const start = model.startsDepartment(top);
  const root = subtree(top, up + down, new Set());
  return <TreeRoot label="Org chart">{start ? DepartmentBox(start, [root]) : root}</TreeRoot>;
}

/** A department's own box, over the people of it who report to the same manager. */
function DepartmentBox(department: TTeamosChartDepartment, items: ReactNode[]) {
  return (
    <TreeItem
      key={`department-${department.id}`}
      node={
        <div
          className="w-fit rounded-md bg-accent-subtle px-3 py-1 text-body-xs-medium text-primary"
          title={department.path.join(" › ")}
        >
          {department.name}
        </div>
      }
    >
      <TreeBranch>{items}</TreeBranch>
    </TreeItem>
  );
}

function PersonCard({
  person,
  kind,
  isMe,
  reports,
  profile,
  onCentre,
}: {
  person: TTeamosChartCard;
  kind: TCardKind;
  isMe: boolean;
  reports: number;
  profile: string;
  onCentre: () => void;
}) {
  const count = reports ? `${reports} direct report${reports === 1 ? "" : "s"}` : "No direct reports";
  return (
    <div
      aria-current={kind === "focus" ? "true" : undefined}
      className={cn(
        "flex w-72 items-start gap-3 rounded-md border px-3 py-2",
        kind === "focus" ? "border-accent-strong bg-accent-subtle" : "border-subtle bg-layer-1"
      )}
    >
      <PersonAvatar person={person} size="md" />
      <div className="flex min-w-0 flex-1 flex-col">
        <button
          type="button"
          onClick={onCentre}
          aria-label={`Centre the chart on ${person.full_name}`}
          className="truncate text-left text-body-sm-medium text-primary hover:underline"
        >
          {person.full_name}
          {isMe ? " (you)" : ""}
        </button>
        <span className="truncate text-body-xs-regular text-secondary">{person.role?.name ?? "—"}</span>
        <span className="text-body-xs-regular text-tertiary">{[person.level.name, count].join(" · ")}</span>
        {kind === "focus" && (
          <Link href={profile} className="w-fit text-body-xs-medium text-accent-primary hover:underline">
            Profile
          </Link>
        )}
      </div>
    </div>
  );
}
