/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { addDepartment, addLevel, addRole } from "@/teamos/people";
import type { TInstancePeople } from "@/teamos/people";

/** The option that opens a creator in a select, beside the rows that exist. */
export const NEW = "__new__";
/** "No one", as a select's value. */
const NONE = "__none__";

const message = (failure: unknown) => (failure instanceof Error ? failure.message : String(failure));

/**
 * A small form inside the People form. It is not a <form> of its own (forms do not nest): Enter in its fields
 * adds, instead of sending the invitation.
 */
function Panel({
  title,
  children,
  error,
  busy,
  addLabel,
  onAdd,
  onCancel,
}: {
  title: string;
  children: ReactNode;
  error: string | null;
  busy: boolean;
  addLabel: string;
  onAdd: () => void;
  onCancel: () => void;
}) {
  const enter = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Enter" && event.target instanceof HTMLInputElement) {
      event.preventDefault();
      onAdd();
    }
  };
  return (
    // oxlint-disable-next-line jsx-a11y/no-static-element-interactions -- only catches Enter from its own fields
    <div onKeyDown={enter} className="flex flex-col gap-3 rounded-md border border-subtle bg-layer-1 p-4">
      <p className="text-body-sm-medium text-primary">{title}</p>
      {children}
      {error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {error}
        </p>
      )}
      <div className="flex gap-2">
        <Button variant="primary" size="sm" stretch="auto" loading={busy} onClick={onAdd} label={addLabel} />
        <Button variant="secondary" size="sm" stretch="auto" onClick={onCancel} label="Cancel" />
      </div>
    </div>
  );
}

type TCreator = {
  people: TInstancePeople;
  /** Reads the workspace's structure again, so the new row is among the options before it is chosen. */
  refresh: () => Promise<unknown>;
  onAdded: (id: string) => void;
  onCancel: () => void;
};

/** Adds a department to the workspace, then chooses it. */
export function NewDepartment({ people, refresh, onAdded, onCancel }: TCreator) {
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const add = () => {
    if (busy) return;
    if (!name.trim()) return setError("Type a name for the department.");
    setBusy(true);
    setError(null);
    void (async () => {
      try {
        const id = await addDepartment({ workspace: people.workspace ?? "", name: name.trim() });
        await refresh();
        onAdded(id);
      } catch (failure) {
        setError(message(failure));
      } finally {
        setBusy(false);
      }
    })();
  };

  return (
    <Panel title="New department" error={error} busy={busy} addLabel="Add department" onAdd={add} onCancel={onCancel}>
      <InputField
        size="lg"
        orientation="vertical"
        name="new_department"
        label="Name"
        description="It is added to the workspace's structure, as in TeamOS › Structure."
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
    </Panel>
  );
}

/**
 * Adds a role (and its level, when that is new too), then chooses it. With a department given it is added there;
 * otherwise one is chosen. With `aboveRank` (a manager for someone on that level) only higher levels are offered,
 * and a new level goes just above it.
 */
export function NewRole({
  people,
  refresh,
  onAdded,
  onCancel,
  departmentId: fixedDepartment,
  aboveRank,
  title,
}: TCreator & { departmentId: string | null; aboveRank: number | null; title: string }) {
  const levels = aboveRank === null ? people.levels : people.levels.filter((l) => l.rank < aboveRank);
  const [name, setName] = useState("");
  const [departmentId, setDepartmentId] = useState<string | null>(fixedDepartment);
  const [levelId, setLevelId] = useState<string | null>(levels.length ? null : NEW);
  const [levelName, setLevelName] = useState("");
  const [reportsTo, setReportsTo] = useState(NONE);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const department = people.departments.find((d) => d.id === departmentId);
  // Where the role's level is (or will be, once added): it reports to a role above that.
  const rank =
    levelId === NEW ? (aboveRank ?? people.levels.length + 1) : people.levels.find((l) => l.id === levelId)?.rank;
  const above = rank === undefined ? [] : people.roles.filter((r) => r.level.rank < rank);

  const add = () => {
    if (busy) return;
    if (!name.trim()) return setError("Type a name for the role.");
    if (!departmentId) return setError("Choose the role's department.");
    if (!levelId) return setError("Choose the role's level.");
    if (levelId === NEW && !levelName.trim()) return setError("Type a name for the new level.");
    setBusy(true);
    setError(null);
    void (async () => {
      const workspace = people.workspace ?? "";
      let level = levelId;
      try {
        if (level === NEW) {
          level = await addLevel({ workspace, name: levelName.trim(), position: aboveRank ?? undefined });
          // The level stays even if the role is refused: choose it, so another try does not add it twice.
          setLevelId(level);
        }
        const id = await addRole({
          workspace,
          name: name.trim(),
          department_id: departmentId,
          level_id: level,
          reports_to_role_id: above.some((r) => r.id === reportsTo) ? reportsTo : null,
        });
        await refresh();
        onAdded(id);
      } catch (failure) {
        setError(message(failure));
        if (level !== levelId) await refresh();
      } finally {
        setBusy(false);
      }
    })();
  };

  return (
    <Panel title={title} error={error} busy={busy} addLabel="Add role" onAdd={add} onCancel={onCancel}>
      <InputField
        size="lg"
        orientation="vertical"
        name="new_role"
        label="Name"
        description={
          fixedDepartment && department
            ? `Added to ${department.path.join(" › ")}, as in TeamOS › Structure.`
            : "Added to the workspace's structure, as in TeamOS › Structure."
        }
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      {!fixedDepartment && (
        <SelectField<string>
          label="Department"
          size="md"
          placeholder={people.departments.length ? "Choose a department" : "Add a department first"}
          disabled={!people.departments.length}
          value={departmentId}
          onValueChange={(value) => setDepartmentId(value)}
          options={people.departments.map((d) => ({ value: d.id, label: d.path.join(" › ") }))}
        />
      )}
      <SelectField<string>
        label="Level"
        hint={aboveRank === null ? "A new level goes at the bottom." : "Only levels above the person's role."}
        size="md"
        placeholder="Choose a level"
        value={levelId}
        onValueChange={(value) => {
          setLevelId(value);
          setReportsTo(NONE);
        }}
        options={[
          ...levels.map((l) => ({ value: l.id, label: l.name })),
          { value: NEW, label: aboveRank === null ? "+ New level…" : "+ New level, just above theirs…" },
        ]}
      />
      {levelId === NEW && (
        <InputField
          size="lg"
          orientation="vertical"
          name="new_level"
          label="New level's name"
          value={levelName}
          onChange={(event) => setLevelName(event.target.value)}
        />
      )}
      <SelectField<string>
        label="This role reports to"
        hint="The role map: who holders of this role report to. Only roles on a higher level."
        size="md"
        disabled={!levelId}
        value={reportsTo}
        onValueChange={(value) => setReportsTo(value ?? NONE)}
        options={[
          { value: NONE, label: "No one" },
          ...above.map((r) => ({ value: r.id, label: `${r.name} · ${r.department.name}` })),
        ]}
      />
    </Panel>
  );
}
