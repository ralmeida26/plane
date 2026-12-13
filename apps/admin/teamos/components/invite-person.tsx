/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import type { FormEvent } from "react";
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { setToast } from "@plane/blocks/toast";
import { WEB_BASE_URL } from "@plane/constants";
import { invitePerson, useInstancePeople } from "@/teamos/people";
import type { TInstancePeople, TInvitePerson } from "@/teamos/people";
import { NEW, NewDepartment, NewRole } from "./new-structure";

/** "Reports to": as the role map says, unless the person has their own reporting role. */
const MAP = "map";
/** What they may do in the workspace: Plane's roles, as its invite form names them. */
const ACCESS = [
  { value: "15", label: "Member" },
  { value: "20", label: "Admin" },
  { value: "5", label: "Guest" },
];

type TForm = {
  email: string;
  name: string;
  access: string;
  departmentId: string | null;
  roleId: string | null;
  reportsTo: string;
  startDate: string;
};

const blank = (today: string | null): TForm => ({
  email: "",
  name: "",
  access: ACCESS[0].value,
  departmentId: null,
  roleId: null,
  reportsTo: MAP,
  startDate: today ?? "",
});

/** What is being added to the workspace's structure from the form, if anything. */
type TAdding = "department" | "role" | "manager" | null;

/**
 * God mode's People page: invite someone new to a workspace and place them in its org chart in one save: "Send
 * invitation" sends Plane's invitation and places them. A department, level or role that is not there yet is added from the form. A refusal
 * shows the server's reason.
 */
export function InvitePerson() {
  const [workspace, setWorkspace] = useState<string | null>(null);
  const { data, error, mutate } = useInstancePeople(workspace);

  if (!data) {
    return error ? (
      <p role="alert" className="text-body-sm-regular text-danger-primary">
        The workspaces could not be read: {error instanceof Error ? error.message : String(error)}
      </p>
    ) : (
      <p className="text-body-sm-regular text-secondary">Loading…</p>
    );
  }
  return (
    <div className="flex max-w-xl flex-col gap-6">
      {data.workspaces.length > 1 && (
        <SelectField<string>
          label="Workspace"
          size="md"
          value={data.workspace}
          onValueChange={(value) => setWorkspace(value)}
          options={data.workspaces.map((w) => ({ value: w.slug, label: w.name }))}
        />
      )}
      {data.refusal ? (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {data.refusal}
        </p>
      ) : (
        // A new form for each workspace: its departments and roles are its own.
        <InviteForm key={data.workspace} people={data} refresh={() => mutate()} />
      )}
    </div>
  );
}

function InviteForm({ people, refresh }: { people: TInstancePeople; refresh: () => Promise<unknown> }) {
  const slug = people.workspace ?? "";
  const [form, setForm] = useState<TForm>(blank(people.today));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState<TAdding>(null);
  const set = (part: Partial<TForm>) => {
    setForm((now) => ({ ...now, ...part }));
  };
  /** A creator's "Add": choose what it added, and close it. */
  const added = (part: Partial<TForm>) => {
    set(part);
    setAdding(null);
  };

  const structure = `${WEB_BASE_URL}/${slug}/teamos/structure/`;
  const roles = people.roles.filter((r) => r.department.id === form.departmentId);
  const role = people.roles.find((r) => r.id === form.roleId);
  const roleMapsTo = people.roles.find((r) => r.id === role?.reports_to_role_id);
  const above = role ? people.roles.filter((r) => r.level.rank < role.level.rank) : [];

  const body = (): TInvitePerson => ({
    workspace: slug,
    email: form.email.trim(),
    invite_role: Number(form.access),
    full_name: form.name.trim(),
    role_id: form.roleId,
    reports_to_role_id: form.reportsTo === MAP ? null : form.reportsTo,
    start_date: form.startDate,
  });

  const check = () => {
    if (!form.email.trim()) throw new Error("Type the email to send the invitation to.");
    if (!form.name.trim()) throw new Error("Type their name, as the org chart shows it.");
    if (adding) throw new Error("Add the new department or role first, or cancel it.");
    if (!form.departmentId) throw new Error("Choose their department.");
    if (!form.roleId) throw new Error("Choose their role.");
    if (!form.startDate) throw new Error("Choose their start date.");
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    void (async () => {
      try {
        check();
        await invitePerson(body());
        setToast({
          type: "success",
          title: `Invited ${form.email.trim()}`,
          message: `${form.name.trim()} is in the org chart as ${role?.name ?? "their role"}. Their login is linked when they sign up.`,
        });
        setForm(blank(people.today));
      } catch (failure) {
        setError(failure instanceof Error ? failure.message : String(failure));
      } finally {
        setBusy(false);
      }
    })();
  };

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <InputField
        size="lg"
        orientation="vertical"
        name="email"
        type="email"
        label="Email"
        description="The invitation goes to this address. They sign up with it."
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
        hint={`What they may do in Plane. The invitation is valid for ${people.valid_days} days.`}
        size="md"
        value={form.access}
        onValueChange={(value) => set({ access: value ?? ACCESS[0].value })}
        options={ACCESS}
      />
      {!people.roles.length && (
        <p className="text-body-sm-regular text-secondary">
          This workspace has no roles yet. Add their department and role below as you go, or set up the whole structure
          in{" "}
          <a href={structure} target="_blank" rel="noreferrer" className="text-accent-primary hover:underline">
            TeamOS › Structure
          </a>
          .
        </p>
      )}
      <SelectField<string>
        label="Department"
        size="md"
        placeholder="Choose a department"
        value={adding === "department" ? NEW : form.departmentId}
        onValueChange={(value) => {
          if (value === NEW) return setAdding("department");
          setAdding(null);
          set({ departmentId: value, roleId: null, reportsTo: MAP });
        }}
        options={[
          ...people.departments.map((d) => ({ value: d.id, label: d.path.join(" › ") })),
          { value: NEW, label: "+ New department…" },
        ]}
      />
      {adding === "department" && (
        <NewDepartment
          people={people}
          refresh={refresh}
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
          ...roles.map((r) => ({ value: r.id, label: `${r.name} · ${r.level.name}` })),
          { value: NEW, label: "+ New role in this department…" },
        ]}
      />
      {adding === "role" && form.departmentId && (
        <NewRole
          title="New role"
          people={people}
          refresh={refresh}
          departmentId={form.departmentId}
          aboveRank={null}
          onAdded={(id) => added({ roleId: id, reportsTo: MAP })}
          onCancel={() => setAdding(null)}
        />
      )}
      <SelectField<string>
        label="Reports to"
        hint="Only roles on a higher level. Leave it to the role map unless this person is the exception."
        size="md"
        disabled={!role || adding === "role"}
        value={adding === "manager" ? NEW : above.some((r) => r.id === form.reportsTo) ? form.reportsTo : MAP}
        onValueChange={(value) => {
          if (value === NEW) return setAdding("manager");
          setAdding(null);
          set({ reportsTo: value ?? MAP });
        }}
        options={[
          { value: MAP, label: roleMapsTo ? `As the role map: ${roleMapsTo.name}` : "As the role map: no one" },
          ...above.map((r) => ({ value: r.id, label: `${r.name} · ${r.department.name}` })),
          { value: NEW, label: "+ New role to report to…" },
        ]}
      />
      {adding === "manager" && role && (
        <NewRole
          title="New role to report to"
          people={people}
          refresh={refresh}
          departmentId={null}
          aboveRank={role.level.rank}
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
        description="The day they join the org chart. Until then they are listed as starting later."
        required
        value={form.startDate}
        onChange={(event) => set({ startDate: event.target.value })}
      />
      {error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {error}
        </p>
      )}
      <div className="flex gap-2">
        <Button variant="primary" size="md" stretch="auto" type="submit" loading={busy} label="Send invitation" />
      </div>
    </form>
  );
}
