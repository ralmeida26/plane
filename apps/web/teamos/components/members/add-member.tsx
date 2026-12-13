/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import type { FormEvent, KeyboardEvent, ReactNode } from "react";
import { observer } from "mobx-react";
import { useParams } from "next/navigation";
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
import { SelectField } from "@makeplane/propel/components/select-field";
import { TextButton } from "@makeplane/propel/components/text-button";
import { setToast } from "@plane/blocks/toast";
import { SendWorkspaceInvitationModal } from "@/components/workspace/members";
import type { TSendWorkspaceInvitationModalProps } from "@/components/workspace/members/invite-modal";
import { useMember } from "@/hooks/store/use-member";
import { useTeamosPeople, useTeamosStructure } from "@/teamos/hooks/use-teamos";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosStructure } from "@/teamos/types";

/** "Reports to": as the role map says, unless the person has their own reporting role. */
const MAP = "map";
/** The option that opens a creator in a select, beside the rows that exist. */
const NEW = "__new__";
/** "No one", as a select's value. */
const NONE = "__none__";
/** What they may do in the workspace: Plane's roles, as its invite form names them. */
const ACCESS = [
  { value: "15", label: "Member" },
  { value: "20", label: "Admin" },
  { value: "5", label: "Guest" },
];

const message = (failure: unknown) => toTeamosError(failure).message;

type TForm = {
  email: string;
  name: string;
  access: string;
  departmentId: string | null;
  roleId: string | null;
  reportsTo: string;
  startDate: string;
};

/** What is being added to the structure from the dialog, if anything. */
type TAdding = "department" | "role" | "manager" | null;

const blank = (): TForm => ({
  email: "",
  name: "",
  access: ACCESS[0].value,
  departmentId: null,
  roleId: null,
  reportsTo: MAP,
  startDate: "",
});

/**
 * "Add member" in Plane's Members settings: invite someone and place them in the org chart in one save
 * (department, role, who they report to, start date): "Send invitation" sends Plane's invitation and places them, with a department, level or role that is not there yet
 * added from the dialog. Plane's own invite, for several people at once without a place in the chart, stays one
 * click away. A workspace admin gives the role (their designation) from the roles there are, and nothing else of the
 * chart: only the instance admin adds departments or roles, a reporting line or a start date. Anyone else gets
 * Plane's invite as it was.
 */
export const TeamosAddMember = observer(function TeamosAddMember(props: TSendWorkspaceInvitationModalProps) {
  const { isOpen, onClose } = props;
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const { getStructure, getError, fetchStructure } = useTeamosStructure();
  const [plane, setPlane] = useState(false);

  useEffect(() => {
    if (isOpen && slug) void fetchStructure(slug).catch(() => undefined);
  }, [isOpen, slug, fetchStructure]);

  const structure = getStructure(slug);
  const close = () => {
    setPlane(false);
    onClose();
  };
  if (plane || getError(slug) || (structure && !structure.can_edit && !structure.can_assign)) {
    return <SendWorkspaceInvitationModal {...props} onClose={close} />;
  }
  return (
    <Dialog
      open={isOpen}
      disablePointerDismissal
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <DialogContent size="md">
        {structure ? (
          <AddMemberForm slug={slug} structure={structure} onClose={close} onPlane={() => setPlane(true)} />
        ) : (
          <DialogMain>
            <DialogBody>
              <p className="text-body-sm-regular text-secondary">Loading…</p>
            </DialogBody>
          </DialogMain>
        )}
      </DialogContent>
    </Dialog>
  );
});

function AddMemberForm({
  slug,
  structure,
  onClose,
  onPlane,
}: {
  slug: string;
  structure: TTeamosStructure;
  onClose: () => void;
  onPlane: () => void;
}) {
  const { save } = useTeamosPeople();
  const {
    workspace: { fetchWorkspaceMemberInvitations },
  } = useMember();
  const [form, setForm] = useState<TForm>(blank);
  const [adding, setAdding] = useState<TAdding>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A workspace admin gives a role and nothing else of the chart.
  const editor = structure.can_edit;
  const set = (part: Partial<TForm>) => {
    setForm((now) => ({ ...now, ...part }));
  };
  /** A creator's "Add": choose what it added, and close it. */
  const added = (part: Partial<TForm>) => {
    set(part);
    setAdding(null);
  };

  const rank = (levelId: string) => structure.levels.find((l) => l.id === levelId)?.rank ?? 0;
  const departmentName = (id: string) => structure.departments.find((d) => d.id === id)?.name ?? "";
  const roles = structure.roles.filter((r) => r.department_id === form.departmentId && r.is_active);
  const role = structure.roles.find((r) => r.id === form.roleId);
  const roleMapsTo = structure.roles.find((r) => r.id === role?.reports_to_role_id);
  const above = role ? structure.roles.filter((r) => rank(r.level_id) < rank(role.level_id)) : [];

  const body = () => ({
    email: form.email.trim(),
    invite_role: Number(form.access),
    full_name: form.name.trim(),
    role_id: form.roleId,
    reports_to_role_id: form.reportsTo === MAP || !editor ? null : form.reportsTo,
    ...(form.startDate && editor ? { start_date: form.startDate } : {}),
  });

  const check = () => {
    if (adding) throw new Error("Add the new department or role first, or cancel it.");
    if (!form.email.trim()) throw new Error("Type the email to send the invitation to.");
    if (!form.name.trim()) throw new Error("Type their name, as the org chart shows it.");
    if (!form.departmentId) throw new Error("Choose their department.");
    if (!form.roleId) throw new Error("Choose their role.");
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    void (async () => {
      try {
        check();
        await save(slug, null, body());
        void fetchWorkspaceMemberInvitations(slug).catch(() => undefined);
        setToast({
          type: "success",
          title: `Invited ${form.email.trim()}`,
          message: `${form.name.trim()} is in the org chart as ${role?.name ?? "their role"}. Their login is linked when they join.`,
        });
        onClose();
      } catch (failure) {
        setError(message(failure));
      } finally {
        setBusy(false);
      }
    })();
  };

  return (
    <form onSubmit={submit} className="flex min-h-0 flex-1 flex-col">
      <DialogMain>
        <DialogHeader>
          <DialogHeading>
            <DialogTitle>Add a member</DialogTitle>
          </DialogHeading>
        </DialogHeader>
        <DialogBody tabIndex={0}>
          <div className="flex flex-col gap-4">
            <>
              <InputField
                size="lg"
                orientation="vertical"
                name="email"
                type="email"
                label="Email"
                description="The invitation goes to this address. They join with it."
                required
                value={form.email}
                onChange={(event) => set({ email: event.target.value })}
              />
              <InputField
                size="lg"
                orientation="vertical"
                name="full_name"
                label="Name"
                description="As the org chart shows it."
                required
                value={form.name}
                onChange={(event) => set({ name: event.target.value })}
              />
              <SelectField<string>
                label="Workspace access"
                hint="What they may do in Plane."
                size="md"
                value={form.access}
                onValueChange={(value) => set({ access: value ?? ACCESS[0].value })}
                options={ACCESS}
              />
              <SelectField<string>
                label="Department"
                size="md"
                placeholder={structure.departments.length ? "Choose a department" : "No departments yet: add one"}
                value={adding === "department" ? NEW : form.departmentId}
                onValueChange={(value) => {
                  if (value === NEW) return setAdding("department");
                  setAdding(null);
                  set({ departmentId: value, roleId: null, reportsTo: MAP });
                }}
                options={[
                  ...structure.departments.map((d) => ({ value: d.id, label: d.path.join(" › ") })),
                  ...(editor ? [{ value: NEW, label: "+ New department…" }] : []),
                ]}
              />
              {adding === "department" && (
                <NewDepartment
                  slug={slug}
                  onAdded={(id) => added({ departmentId: id, roleId: null, reportsTo: MAP })}
                  onCancel={() => setAdding(null)}
                />
              )}
              <SelectField<string>
                label="Role"
                size="md"
                placeholder={form.departmentId ? "Choose a role" : "Choose the department first"}
                disabled={!form.departmentId || adding === "department"}
                value={adding === "role" ? NEW : form.roleId}
                onValueChange={(value) => {
                  if (value === NEW) return setAdding("role");
                  setAdding(null);
                  set({ roleId: value, reportsTo: MAP });
                }}
                options={[
                  ...roles.map((r) => ({
                    value: r.id,
                    label: `${r.name} · ${structure.levels.find((l) => l.id === r.level_id)?.name ?? ""}`,
                  })),
                  ...(editor ? [{ value: NEW, label: "+ New role in this department…" }] : []),
                ]}
              />
              {adding === "role" && form.departmentId && (
                <NewRole
                  title="New role"
                  slug={slug}
                  structure={structure}
                  departmentId={form.departmentId}
                  aboveRank={null}
                  onAdded={(id) => added({ roleId: id, reportsTo: MAP })}
                  onCancel={() => setAdding(null)}
                />
              )}
              {editor && (
                <>
                  <SelectField<string>
                    label="Reports to"
                    hint="Only roles on a higher level. Leave it to the role map unless this person is the exception."
                    size="md"
                    disabled={!role || adding === "role"}
                    value={
                      adding === "manager" ? NEW : above.some((r) => r.id === form.reportsTo) ? form.reportsTo : MAP
                    }
                    onValueChange={(value) => {
                      if (value === NEW) return setAdding("manager");
                      setAdding(null);
                      set({ reportsTo: value ?? MAP });
                    }}
                    options={[
                      {
                        value: MAP,
                        label: roleMapsTo ? `As the role map: ${roleMapsTo.name}` : "As the role map: no one",
                      },
                      ...above.map((r) => ({ value: r.id, label: `${r.name} · ${departmentName(r.department_id)}` })),
                      { value: NEW, label: "+ New role to report to…" },
                    ]}
                  />
                  {adding === "manager" && role && (
                    <NewRole
                      title="New role to report to"
                      slug={slug}
                      structure={structure}
                      departmentId={null}
                      aboveRank={rank(role.level_id)}
                      onAdded={(id) => added({ reportsTo: id })}
                      onCancel={() => setAdding(null)}
                    />
                  )}
                  <InputField
                    size="lg"
                    orientation="vertical"
                    name="start_date"
                    type="date"
                    label="Start date"
                    description="The day they join the org chart. Left empty, today."
                    value={form.startDate}
                    onChange={(event) => set({ startDate: event.target.value })}
                  />
                </>
              )}
              <div>
                <TextButton
                  variant="primary"
                  size="md"
                  onClick={onPlane}
                  label="Invite several people without placing them in the chart"
                />
              </div>
            </>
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
        <Button variant="primary" size="md" stretch="auto" type="submit" loading={busy} label="Send invitation" />
      </DialogActions>
    </form>
  );
}

/**
 * A small form inside the dialog's form. It is not a <form> of its own (forms do not nest): Enter in its fields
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
  slug: string;
  onAdded: (id: string) => void;
  onCancel: () => void;
};

/** Adds a department to the structure (the Structure page's own add), then chooses it. */
function NewDepartment({ slug, onAdded, onCancel }: TCreator) {
  const { change } = useTeamosStructure();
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
        const answer = await change(slug, "post", "departments/", { name: name.trim() });
        if (answer.id) onAdded(answer.id);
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
        description="Added to the workspace's structure, as in TeamOS › Structure."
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
function NewRole({
  slug,
  structure,
  onAdded,
  onCancel,
  departmentId: fixedDepartment,
  aboveRank,
  title,
}: TCreator & {
  structure: TTeamosStructure;
  departmentId: string | null;
  aboveRank: number | null;
  title: string;
}) {
  const { change } = useTeamosStructure();
  // The structure answers its levels top first.
  const allLevels = structure.levels;
  const levels = aboveRank === null ? allLevels : allLevels.filter((l) => l.rank < aboveRank);
  const [name, setName] = useState("");
  const [departmentId, setDepartmentId] = useState<string | null>(fixedDepartment);
  const [levelId, setLevelId] = useState<string | null>(levels.length ? null : NEW);
  const [levelName, setLevelName] = useState("");
  const [reportsTo, setReportsTo] = useState(NONE);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const department = structure.departments.find((d) => d.id === departmentId);
  const rankOf = (id: string) => structure.levels.find((l) => l.id === id)?.rank;
  // Where the role's level is (or will be, once added): it reports to a role above that.
  const rank = levelId === NEW ? (aboveRank ?? allLevels.length + 1) : levelId ? rankOf(levelId) : undefined;
  const above = rank === undefined ? [] : structure.roles.filter((r) => (rankOf(r.level_id) ?? rank) < rank);
  const departmentName = (id: string) => structure.departments.find((d) => d.id === id)?.name ?? "";

  const add = () => {
    if (busy) return;
    if (!name.trim()) return setError("Type a name for the role.");
    if (!departmentId) return setError("Choose the role's department.");
    if (!levelId) return setError("Choose the role's level.");
    if (levelId === NEW && !levelName.trim()) return setError("Type a name for the new level.");
    setBusy(true);
    setError(null);
    void (async () => {
      try {
        let level = levelId;
        if (level === NEW) {
          const made = await change(slug, "post", "levels/", {
            name: levelName.trim(),
            ...(aboveRank === null ? {} : { position: aboveRank }),
          });
          if (!made.id) throw new Error("The level was not added.");
          level = made.id;
          // The level stays even if the role is refused: choose it, so another try does not add it twice.
          setLevelId(level);
        }
        const answer = await change(slug, "post", "roles/", {
          name: name.trim(),
          department_id: departmentId,
          level_id: level,
          reports_to_role_id: above.some((r) => r.id === reportsTo) ? reportsTo : null,
        });
        if (answer.id) onAdded(answer.id);
      } catch (failure) {
        setError(message(failure));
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
          placeholder={structure.departments.length ? "Choose a department" : "Add a department first"}
          disabled={!structure.departments.length}
          value={departmentId}
          onValueChange={(value) => setDepartmentId(value)}
          options={structure.departments.map((d) => ({ value: d.id, label: d.path.join(" › ") }))}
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
          ...above.map((r) => ({ value: r.id, label: `${r.name} · ${departmentName(r.department_id)}` })),
        ]}
      />
    </Panel>
  );
}
