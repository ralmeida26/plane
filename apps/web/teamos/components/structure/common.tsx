/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { Button } from "@makeplane/propel/components/button";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import { InputField } from "@makeplane/propel/components/input-field";
import { setToast } from "@plane/blocks/toast";
import { useTeamosStructure } from "@/teamos/hooks/use-teamos";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosStructureMethod } from "@/teamos/services/structure.service";
import type { TTeamosPermissionSource, TTeamosSetting, TTeamosStructureChange, TTeamosTerms } from "@/teamos/types";

/** What the Structure page calls each setting of a level or a role. */
export const SETTING_LABELS: Record<TTeamosSetting, string> = {
  can_create_tickets: "Create tickets",
  can_create_projects: "Create projects",
  can_assign: "Assign work",
  can_reassign: "Reassign work",
  can_edit_chart: "Manage the company set-up",
  assign_scope: "Assigns to",
  visibility_scope: "Sees",
  assign_departments: "Named departments",
};

export const ASSIGN_SCOPE_LABELS = { own: "Own department", named: "Own and named departments", any: "Any department" };
export const VISIBILITY_SCOPE_LABELS = {
  self: "Own work only",
  own: "Own department",
  below: "Own department and below",
  all: "Every department",
};

export const SOURCE_LABELS: Record<TTeamosPermissionSource, string> = {
  role: "role",
  level: "level",
  auto: "automatic",
  admin: "workspace admin",
  not_in_chart: "not in the chart",
};

export const plural = (count: number, one: string, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;

/** The company's word for a step of the ladder, for a label or the start of a sentence (Level, Levels, A) and
 * for mid-sentence (level, levels, a). A word in capitals after its first letter, "JG", keeps them. */
export type TLevelWords = { Level: string; Levels: string; level: string; levels: string; A: string; a: string };

const capital = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);
const lower = (word: string) =>
  word.slice(1) === word.slice(1).toLowerCase() ? word.charAt(0).toLowerCase() + word.slice(1) : word;

export function levelWords(terms?: TTeamosTerms): TLevelWords {
  const one = terms?.level || "Level";
  const many = terms?.levels || `${one}s`;
  const a = `${/^[aeiou]/i.test(one) ? "an" : "a"} ${lower(one)}`;
  return { Level: capital(one), Levels: capital(many), level: lower(one), levels: lower(many), A: capital(a), a };
}

/**
 * A change of the structure from a button or a select: the store keeps the new structure; a toast says
 * what was done, or the real reason it was refused. Resolves to the answer, or null when refused.
 */
export function useStructureChange(workspaceSlug: string) {
  const { change } = useTeamosStructure();
  return async (
    method: TTeamosStructureMethod,
    path: string,
    data: object = {},
    done?: string
  ): Promise<TTeamosStructureChange | null> => {
    try {
      const answer = await change(workspaceSlug, method, path, data);
      if (done) setToast({ type: "success", title: done });
      return answer;
    } catch (error) {
      setToast({ type: "error", title: "Not saved", message: toTeamosError(error).message });
      return null;
    }
  };
}

type TStructureDialogProps = {
  open: boolean;
  title: string;
  submitLabel: string;
  danger?: boolean;
  onClose: () => void;
  /** Saves; a thrown error's reason is shown in the dialog, which stays open. */
  onSubmit: () => Promise<void>;
  children: ReactNode;
};

/** A dialog of the Structure page: Plane's dialog, with the reason of a refusal shown above its buttons. */
export function StructureDialog({
  open,
  title,
  submitLabel,
  danger,
  onClose,
  onSubmit,
  children,
}: TStructureDialogProps) {
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open) setError(null);
  }, [open]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await onSubmit();
      onClose();
    } catch (failure) {
      setError(toTeamosError(failure).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => {
        if (!isOpen) onClose();
      }}
    >
      <DialogContent size="md">
        <form onSubmit={(event) => void submit(event)} className="flex min-h-0 flex-1 flex-col">
          <DialogMain>
            <DialogHeader>
              <DialogHeading>
                <DialogTitle>{title}</DialogTitle>
              </DialogHeading>
            </DialogHeader>
            <DialogBody tabIndex={0}>
              <div className="flex flex-col gap-4">
                {children}
                {error && (
                  <p role="alert" className="text-body-sm-regular text-danger-primary">
                    {error}
                  </p>
                )}
              </div>
            </DialogBody>
          </DialogMain>
          <DialogActions>
            <Button variant="secondary" size="md" stretch="auto" onClick={onClose} label="Cancel" />
            <Button
              variant={danger ? "danger" : "primary"}
              size="md"
              stretch="auto"
              type="submit"
              loading={saving}
              label={submitLabel}
            />
          </DialogActions>
        </form>
      </DialogContent>
    </Dialog>
  );
}

type TNameDialogProps = {
  open: boolean;
  title: string;
  label: string;
  initial?: string;
  submitLabel?: string;
  onClose: () => void;
  /** Saves the name, trimmed; a refusal stays in the dialog with its reason. */
  save: (name: string) => Promise<unknown>;
};

/** A dialog with one name field: add or rename a level or a department. */
export function NameDialog({
  open,
  title,
  label,
  initial = "",
  submitLabel = "Save",
  onClose,
  save,
}: TNameDialogProps) {
  const [name, setName] = useState(initial);
  useEffect(() => {
    if (open) setName(initial);
  }, [open, initial]);
  return (
    <StructureDialog
      open={open}
      title={title}
      submitLabel={submitLabel}
      onClose={onClose}
      onSubmit={async () => {
        if (!name.trim()) throw new Error(`Type a ${label.toLowerCase()}.`);
        await save(name.trim());
      }}
    >
      <InputField
        size="lg"
        orientation="vertical"
        name="name"
        label={label}
        required
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
    </StructureDialog>
  );
}

/** A table of the Structure page, as Plane draws its settings tables. */
export function StructureTable({ head, empty, children }: { head: string[]; empty: string; children: ReactNode[] }) {
  if (children.length === 0) return <p className="text-body-sm-regular text-tertiary">{empty}</p>;
  return (
    <div className="overflow-x-auto rounded-md border border-subtle">
      <table className="w-full text-left text-body-sm-regular">
        <thead className="bg-layer-1 text-tertiary">
          <tr>
            {head.map((label) => (
              <th key={label || "actions"} scope="col" className="px-3 py-2 font-medium whitespace-nowrap">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-subtle text-primary">{children}</tbody>
      </table>
    </div>
  );
}

/** A row's buttons, at the end of the row. */
export function RowActions({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap justify-end gap-2">{children}</div>;
}

export const cell = "px-3 py-2 align-middle";
