/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { ReactNode } from "react";

/**
 * A tree drawn as nested lists, top down: each node's branch is indented under it, and a line joins each
 * child to it. My chart (people) and Structure › Roles (roles) draw theirs with it.
 */
export function TreeRoot({ label, children }: { label: string; children: ReactNode }) {
  return (
    <ul aria-label={label} className="flex flex-col gap-2">
      {children}
    </ul>
  );
}

/** The children of a node, under it. */
export function TreeBranch({ children }: { children: ReactNode }) {
  return (
    <ul className="ml-6 flex flex-col gap-2 border-l border-subtle pt-2 pl-6 [&>li]:relative [&>li]:before:absolute [&>li]:before:top-6 [&>li]:before:-left-6 [&>li]:before:w-6 [&>li]:before:border-t [&>li]:before:border-subtle [&>li]:before:content-['']">
      {children}
    </ul>
  );
}

/** One node, and its branch when it has one. */
export function TreeItem({ node, children }: { node: ReactNode; children?: ReactNode }) {
  return (
    <li className="flex flex-col">
      {node}
      {children}
    </li>
  );
}
