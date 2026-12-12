/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import { observer } from "mobx-react";
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { useTeamosStructure } from "@/teamos/hooks/use-teamos";
import type { TTeamosLevel, TTeamosStructure } from "@/teamos/types";
import {
  NameDialog,
  RowActions,
  StructureDialog,
  StructureTable,
  cell,
  levelWords,
  plural,
  useStructureChange,
} from "./common";

type TDialog = { kind: "add" } | { kind: "ladder" } | { kind: "rename"; level: TTeamosLevel } | null;

/** Structure › Levels: the company's ladder, top first. A role may only report to a role on a higher level. */
export const StructureLevels = observer(function StructureLevels({
  workspaceSlug,
  structure,
}: {
  workspaceSlug: string;
  structure: TTeamosStructure;
}) {
  const { change } = useTeamosStructure();
  const run = useStructureChange(workspaceSlug);
  const [dialog, setDialog] = useState<TDialog>(null);
  const [ladder, setLadder] = useState("");
  const { levels, can_edit: canEdit } = structure;
  const words = levelWords(structure.terms);

  const move = (index: number, by: -1 | 1) => {
    const order = levels.map((level) => level.id);
    [order[index], order[index + by]] = [order[index + by], order[index]];
    const level = levels[index];
    return run(
      "post",
      "levels/order/",
      { order },
      `Moved the ${words.level} "${level.name}" ${by < 0 ? "up" : "down"}.`
    );
  };

  return (
    <section aria-labelledby="structure-levels" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-col gap-1">
          <h2 id="structure-levels" className="text-body-md-medium text-primary">
            {words.Levels}
          </h2>
          <p className="text-body-sm-regular text-secondary">
            The ladder, top first. A role may only report to a role on a higher {words.level}.
          </p>
        </div>
        {canEdit && (
          <div className="flex gap-2">
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              label="Type the ladder"
              onClick={() => {
                setLadder(levels.map((level) => level.name).join(" > "));
                setDialog({ kind: "ladder" });
              }}
            />
            <Button
              variant="primary"
              size="sm"
              stretch="auto"
              label={`Add ${words.a}`}
              onClick={() => setDialog({ kind: "add" })}
            />
          </div>
        )}
      </div>
      <StructureTable
        head={canEdit ? [words.Level, "Roles", ""] : [words.Level, "Roles"]}
        empty={`No ${words.levels} yet.`}
      >
        {levels.map((level, index) => (
          <tr key={level.id}>
            <td className={cell}>{level.name}</td>
            <td className={cell}>{plural(level.role_count, "role")}</td>
            {canEdit && (
              <td className={cell}>
                <RowActions>
                  <Button
                    variant="ghost"
                    size="sm"
                    stretch="auto"
                    label="Move up"
                    aria-label={`Move the ${words.level} ${level.name} up`}
                    disabled={index === 0}
                    onClick={() => void move(index, -1)}
                  />
                  <Button
                    variant="ghost"
                    size="sm"
                    stretch="auto"
                    label="Move down"
                    aria-label={`Move the ${words.level} ${level.name} down`}
                    disabled={index === levels.length - 1}
                    onClick={() => void move(index, 1)}
                  />
                  <Button
                    variant="secondary"
                    size="sm"
                    stretch="auto"
                    label="Rename"
                    aria-label={`Rename the ${words.level} ${level.name}`}
                    onClick={() => setDialog({ kind: "rename", level })}
                  />
                  <Button
                    variant="danger-outline"
                    size="sm"
                    stretch="auto"
                    label="Retire"
                    aria-label={`Retire the ${words.level} ${level.name}`}
                    onClick={() =>
                      void run("delete", `levels/${level.id}/`, {}, `Retired the ${words.level} "${level.name}".`)
                    }
                  />
                </RowActions>
              </td>
            )}
          </tr>
        ))}
      </StructureTable>

      <NameDialog
        open={dialog?.kind === "add"}
        title={`Add ${words.a}`}
        label={`${words.Level} name`}
        submitLabel={`Add the ${words.level}`}
        onClose={() => setDialog(null)}
        save={(name) => change(workspaceSlug, "post", "levels/", { name })}
      />
      <NameDialog
        open={dialog?.kind === "rename"}
        title={dialog?.kind === "rename" ? `Rename the ${words.level} "${dialog.level.name}"` : ""}
        label={`${words.Level} name`}
        initial={dialog?.kind === "rename" ? dialog.level.name : ""}
        onClose={() => setDialog(null)}
        save={(name) =>
          dialog?.kind === "rename"
            ? change(workspaceSlug, "patch", `levels/${dialog.level.id}/`, { name })
            : Promise.resolve()
        }
      />
      <StructureDialog
        open={dialog?.kind === "ladder"}
        title="Type the ladder"
        submitLabel="Save the ladder"
        onClose={() => setDialog(null)}
        onSubmit={async () => {
          await change(workspaceSlug, "post", "levels/ladder/", { line: ladder });
        }}
      >
        <InputField
          size="lg"
          orientation="vertical"
          name="ladder"
          label={`${words.Levels}, from the top down`}
          description={`Separate them with >, for example: Director > Manager > Staff. ${words.A} that does not exist yet is added; when the line names every ${words.level}, the ladder also takes its order.`}
          value={ladder}
          onChange={(event) => setLadder(event.target.value)}
        />
      </StructureDialog>
    </section>
  );
});
