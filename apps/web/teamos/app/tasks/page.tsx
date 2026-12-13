/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useMemo, useState } from "react";
import { observer } from "mobx-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import useSWR from "swr";
import { Badge } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { SelectField } from "@makeplane/propel/components/select-field";
import { Tab, Tabs, TabsList } from "@makeplane/propel/components/tabs";
import { setToast } from "@plane/blocks/toast";
import { PageHead } from "@/components/core/page-title";
import { StructureTable, cell } from "@/teamos/components/structure/common";
import { GROUP_LABELS, PRIORITY_LABELS, TABS, day, plural, tasksService } from "@/teamos/components/tasks/common";
import {
  BulkReassignDialog,
  IntakeDialog,
  NewTaskDialog,
  SaveFilterDialog,
} from "@/teamos/components/tasks/task-dialogs";
import { TaskPanel } from "@/teamos/components/tasks/task-panel";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosTaskPerson, TTeamosTasksMeta } from "@/teamos/types";

/** The filters a saved filter keeps (tickets.py FILTER_KEYS), as the page's address carries them. */
const FILTER_KEYS = ["department", "type", "status", "owner", "q", "overdue", "due_from", "due_to", "archived"];
const ANY = "any";
const OPEN = "open";
const ALL = "all";

/** The Tasks project is not ready: say why, and let an admin of the workspace pick one. */
function NotSetUp({ slug, meta, onPicked }: { slug: string; meta: TTeamosTasksMeta; onPicked: () => void }) {
  const projects = useSWR(meta.me.is_admin ? ["TEAMOS_TASKS_PROJECT", slug] : null, () => tasksService.project(slug));
  const [choice, setChoice] = useState<string | null>(null);
  const project = meta.project;
  return (
    <section aria-label="Setting up tasks" className="flex max-w-2xl flex-col gap-3">
      {!project && (
        <p className="text-body-sm-regular text-secondary">
          Tasks are not set up in this workspace yet: an admin of the workspace picks the Tasks project, whose work
          items the tasks are.
        </p>
      )}
      {project && project.missing.length > 0 && (
        <p className="text-body-sm-regular text-secondary">
          The Tasks project, {project.name}, has no state in Plane&apos;s{" "}
          {project.missing.map((group) => `"${group}"`).join(", ")} group: add one in{" "}
          <Link
            href={`/${slug}/settings/projects/${project.id}/states`}
            className="text-accent-primary hover:underline"
          >
            the project&apos;s settings, under States
          </Link>
          , and tasks can be made again.
        </p>
      )}
      {projects.data?.projects && (
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-64">
            <SelectField<string>
              label="Tasks project"
              size="md"
              placeholder="Choose a project"
              value={choice}
              onValueChange={(value) => setChoice(value)}
              options={projects.data.projects.map((p) => ({ value: p.id, label: `${p.name} (${p.identifier})` }))}
            />
          </div>
          <Button
            variant="primary"
            size="md"
            stretch="auto"
            label="Make it the Tasks project"
            onClick={() => {
              if (!choice) return;
              tasksService.pickProject(slug, choice).then(
                (answer) => {
                  setToast({ type: "success", title: answer.done });
                  return onPicked();
                },
                (failure) => setToast({ type: "error", title: "Not picked", message: toTeamosError(failure).message })
              );
            }}
          />
        </div>
      )}
    </section>
  );
}

/**
 * /:workspaceSlug/teamos/tasks: the company's tasks, as the org chart arranges them. My work, the department
 * queue with its people, what I made, what waits on others, everything I see and the records; with filters,
 * saved filters, and a task's own panel. Each task is a work item of the Tasks project, also in Plane's pages.
 */
function TasksPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const router = useRouter();
  const searchParams = useSearchParams();
  const route = useMemo(() => Object.fromEntries(searchParams.entries()) as Record<string, string>, [searchParams]);
  const tab = TABS.find((t) => t.id === route.tab) ?? TABS[0];

  const meta = useSWR(slug ? ["TEAMOS_TASKS_META", slug] : null, () => tasksService.meta(slug), {
    revalidateOnFocus: false,
  });
  const ready = !!meta.data?.ready;
  const query = useMemo(() => {
    const out: Record<string, string> = { view: tab.view };
    if (tab.parents) out.parents = tab.parents;
    for (const key of FILTER_KEYS) if (route[key]) out[key] = route[key];
    if (!route.status) out.status = OPEN;
    if (route.status === ALL) delete out.status;
    return out;
  }, [tab, route]);
  const list = useSWR(
    ready ? ["TEAMOS_TASKS", slug, JSON.stringify(query)] : null,
    () => tasksService.list(slug, query),
    {
      revalidateOnFocus: false,
    }
  );
  const filters = useSWR(slug ? ["TEAMOS_FILTERS", slug] : null, () => tasksService.filters(slug), {
    revalidateOnFocus: false,
  });

  const [dialog, setDialog] = useState<"new" | "intake" | "save" | null>(null);
  const [moving, setMoving] = useState<TTeamosTaskPerson | null>(null);
  const [find, setFind] = useState(route.q ?? "");
  const [running, setRunning] = useState(false);

  /** Goes to the same page with these settings; null or "" takes one away. */
  const go = (change: Record<string, string | null>, replace = false) => {
    const next = new URLSearchParams(searchParams.toString());
    for (const [key, value] of Object.entries(change)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    const text = next.toString();
    const to = `/${slug}/teamos/tasks/${text ? `?${text}` : ""}`;
    if (replace) router.replace(to);
    else router.push(to);
  };
  useEffect(() => {
    if ((route.q ?? "") === find.trim()) return;
    const timer = setTimeout(() => go({ q: find.trim() || null }, true), 300);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a pause in typing applies the words
  }, [find]);

  const refresh = () => {
    void list.mutate();
    void meta.mutate();
  };
  const filtered = FILTER_KEYS.some((key) => route[key]);
  const saving: Record<string, string> = { view: tab.view, ...(tab.parents ? { parents: tab.parents } : {}) };
  for (const key of FILTER_KEYS) if (route[key]) saving[key] = route[key];

  const m = meta.data;
  const tasks = list.data?.tasks ?? [];

  return (
    <>
      <PageHead title="Tasks" />
      <div className="flex size-full flex-col gap-5 overflow-y-auto p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex flex-col gap-2">
            <h1 className="text-h4-semibold text-primary">Tasks</h1>
            <p className="max-w-2xl text-body-sm-regular text-secondary">
              Work from anyone to anyone, as the org chart arranges it.
              {m?.project && ready && <> Each task is a work item of the {m.project.name} project.</>}
            </p>
          </div>
          {m && ready && (m.me.can_create || m.me.can_run_rules) && (
            <div className="flex flex-wrap gap-2">
              {m.me.can_run_rules && (
                <Button
                  variant="secondary"
                  size="sm"
                  stretch="auto"
                  label="Run the rules now"
                  loading={running}
                  onClick={() => {
                    setRunning(true);
                    tasksService
                      .runRules(slug)
                      .then(
                        (answer) => {
                          if (answer.failed.length > 0)
                            setToast({
                              type: "error",
                              title: "Some rules did not run",
                              message: [answer.summary, ...answer.failed].join(" "),
                            });
                          else setToast({ type: "success", title: "Ran the rules.", message: answer.summary });
                          return refresh();
                        },
                        (failure) =>
                          setToast({
                            type: "error",
                            title: "The rules did not run",
                            message: toTeamosError(failure).message,
                          })
                      )
                      .finally(() => setRunning(false));
                  }}
                />
              )}
              {m.me.can_create && m.templates.length > 0 && (
                <Button
                  variant="secondary"
                  size="sm"
                  stretch="auto"
                  label="Fill in an intake"
                  onClick={() => setDialog("intake")}
                />
              )}
              {m.me.can_create && (
                <Button variant="primary" size="sm" stretch="auto" label="New task" onClick={() => setDialog("new")} />
              )}
            </div>
          )}
        </div>
        {meta.error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            The tasks could not be read: {toTeamosError(meta.error).message}
          </p>
        )}
        {!m && !meta.error && <p className="text-body-sm-regular text-tertiary">Reading the tasks…</p>}
        {m && !ready && <NotSetUp slug={slug} meta={m} onPicked={refresh} />}
        {m && ready && (
          <>
            <Tabs
              variant="underline"
              value={tab.id}
              onValueChange={(value) => {
                if (typeof value === "string") go({ tab: value === TABS[0].id ? null : value, department: null });
              }}
            >
              <TabsList>
                {TABS.map((t) => (
                  <Tab key={t.id} value={t.id} label={t.label} />
                ))}
              </TabsList>
            </Tabs>

            <section aria-label="Filters" className="flex flex-wrap items-end gap-3">
              <div className="w-72">
                <InputField
                  size="md"
                  orientation="vertical"
                  name="q"
                  label="Find"
                  placeholder={`Words, or ${m.project?.identifier ?? "KEY"}-12`}
                  value={find}
                  onChange={(event) => setFind(event.target.value)}
                />
              </div>
              <div>
                <SelectField<string>
                  label="Status"
                  size="md"
                  value={route.status || OPEN}
                  onValueChange={(value) => go({ status: value === OPEN ? null : value })}
                  options={[
                    { value: OPEN, label: "Open" },
                    ...Object.entries(GROUP_LABELS).map(([value, label]) => ({ value, label })),
                    { value: ALL, label: "All" },
                  ]}
                />
              </div>
              <div>
                <SelectField<string>
                  label="Department"
                  size="md"
                  value={route.department || list.data?.department_id || ANY}
                  onValueChange={(value) => go({ department: value === ANY ? null : value })}
                  options={[
                    ...(tab.view === "team" ? [] : [{ value: ANY, label: "Any department" }]),
                    ...m.departments.map((d) => ({ value: d.id, label: d.path || d.name })),
                  ]}
                />
              </div>
              <div>
                <SelectField<string>
                  label="Type"
                  size="md"
                  value={route.type || ANY}
                  onValueChange={(value) => go({ type: value === ANY ? null : value })}
                  options={[{ value: ANY, label: "Any type" }, ...m.types.map((t) => ({ value: t.id, label: t.name }))]}
                />
              </div>
              <div>
                <SelectField<string>
                  label="Owner"
                  size="md"
                  value={route.owner || ANY}
                  onValueChange={(value) => go({ owner: value === ANY ? null : value })}
                  options={[
                    { value: ANY, label: "Anyone" },
                    { value: "none", label: "Nobody (in a queue)" },
                    ...m.people.map((p) => ({ value: p.user_id, label: p.name })),
                  ]}
                />
              </div>
              <CheckboxField
                size="md"
                label="Overdue only"
                checked={route.overdue === "1"}
                onCheckedChange={(checked) => go({ overdue: checked ? "1" : null })}
              />
              <CheckboxField
                size="md"
                label="Archived"
                checked={route.archived === "1"}
                onCheckedChange={(checked) => go({ archived: checked ? "1" : null })}
              />
              {filtered && (
                <Button
                  variant="secondary"
                  size="sm"
                  stretch="auto"
                  label="Clear filters"
                  onClick={() => {
                    setFind("");
                    go(Object.fromEntries(FILTER_KEYS.map((key) => [key, null])));
                  }}
                />
              )}
              <Button
                variant="secondary"
                size="sm"
                stretch="auto"
                label="Save this filter"
                onClick={() => setDialog("save")}
              />
            </section>

            {(filters.data?.filters.length ?? 0) > 0 && (
              <section aria-label="Saved filters" className="flex flex-wrap items-center gap-2">
                <span className="text-body-sm-medium text-secondary">Saved:</span>
                {filters.data!.filters.map((f) => (
                  <span key={f.id} className="flex items-center gap-1 rounded-md border border-subtle px-2 py-1">
                    <button
                      type="button"
                      className="text-body-sm-regular text-accent-primary hover:underline"
                      onClick={() => {
                        const saved = f.filter;
                        const next: Record<string, string | null> = {
                          tab:
                            saved.parents === "only" ? "records" : saved.view === "mine" ? null : (saved.view ?? null),
                          task: null,
                        };
                        for (const key of FILTER_KEYS) next[key] = saved[key] ?? null;
                        setFind(saved.q ?? "");
                        go(next);
                      }}
                    >
                      {f.pinned ? `★ ${f.name}` : f.name}
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete the saved filter ${f.name}`}
                      className="text-body-sm-regular text-tertiary hover:text-danger-primary"
                      onClick={() =>
                        tasksService.deleteFilter(slug, f.id).then(
                          () => void filters.mutate(),
                          (failure) =>
                            setToast({ type: "error", title: "Not deleted", message: toTeamosError(failure).message })
                        )
                      }
                    >
                      ×
                    </button>
                  </span>
                ))}
              </section>
            )}

            {list.error && (
              <p role="alert" className="text-body-sm-regular text-danger-primary">
                The list could not be read: {toTeamosError(list.error).message}
              </p>
            )}

            {list.data?.members && list.data.department && (
              <section aria-labelledby="tasks-team" className="flex flex-col gap-2">
                <h2 id="tasks-team" className="text-body-md-medium text-primary">
                  {list.data.department.name}: its people
                </h2>
                <StructureTable
                  head={["Person", "Role", "Open tasks", ""]}
                  empty="Nobody in this department has a login."
                >
                  {list.data.members.map((person) => (
                    <tr key={person.user_id}>
                      <td className={cell}>
                        {person.name}
                        {person.user_id === list.data?.lead_user_id ? " (lead)" : ""}
                      </td>
                      <td className={cell}>{person.role_name}</td>
                      <td className={cell}>
                        {person.open_tasks} of {m.open_limit}
                      </td>
                      <td className={cell}>
                        {list.data?.can_run_queue && person.open_tasks > 0 && (
                          <div className="flex justify-end">
                            <Button
                              variant="secondary"
                              size="sm"
                              stretch="auto"
                              label="Move their tickets"
                              aria-label={`Move the open tickets of ${person.name}`}
                              onClick={() => setMoving(person)}
                            />
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </StructureTable>
              </section>
            )}

            <section aria-label="Tasks" className="flex flex-col gap-2">
              {!list.data && !list.error && <p className="text-body-sm-regular text-tertiary">Reading the list…</p>}
              {list.data && (
                <p className="text-body-sm-regular text-secondary">
                  {plural(tasks.length, tab.id === "records" ? "record" : "task")}
                </p>
              )}
              {list.data && (
                <StructureTable
                  head={["Task", "State", "Owner", "Department", "Deadline", "Priority", ""]}
                  empty={filtered ? "No task matches these filters." : "No tasks here."}
                >
                  {tasks.map((t) => (
                    <tr key={t.id}>
                      <td className={cell}>
                        <button type="button" className="text-left hover:underline" onClick={() => go({ task: t.id })}>
                          <span className="text-tertiary">{t.key}</span> <span className="font-medium">{t.name}</span>
                        </button>
                        <div className="text-caption-md-regular text-tertiary">
                          {[t.type_name, t.parent ? `of ${t.parent.key} ${t.parent.name}` : null]
                            .filter(Boolean)
                            .join(", ")}
                        </div>
                      </td>
                      <td className={cell}>{t.state.name}</td>
                      <td className={cell}>{t.owner_name ?? <span className="text-tertiary">In the queue</span>}</td>
                      <td className={cell}>{t.department_name ?? "—"}</td>
                      <td className={cell}>
                        <span className="flex items-center gap-1">
                          {day(t.deadline)}
                          {t.overdue && <Badge variant="danger" size="sm" label="Overdue" />}
                        </span>
                      </td>
                      <td className={cell}>{PRIORITY_LABELS[t.priority] ?? t.priority}</td>
                      <td className={cell}>
                        {t.can_take && (
                          <div className="flex justify-end">
                            <Button
                              variant="secondary"
                              size="sm"
                              stretch="auto"
                              label="Take"
                              aria-label={`Take ${t.key}`}
                              onClick={() =>
                                tasksService.act(slug, t.id, "take").then(
                                  () => {
                                    setToast({ type: "success", title: `You own ${t.key}.` });
                                    return refresh();
                                  },
                                  (failure) =>
                                    setToast({
                                      type: "error",
                                      title: "Not taken",
                                      message: toTeamosError(failure).message,
                                    })
                                )
                              }
                            />
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </StructureTable>
              )}
            </section>

            <TaskPanel
              workspaceSlug={slug}
              meta={m}
              taskId={route.task ?? null}
              onOpen={(id) => go({ task: id })}
              onClose={() => go({ task: null })}
              onChanged={refresh}
            />
            <NewTaskDialog
              open={dialog === "new"}
              workspaceSlug={slug}
              meta={m}
              onClose={() => setDialog(null)}
              onDone={refresh}
            />
            <IntakeDialog
              open={dialog === "intake"}
              workspaceSlug={slug}
              meta={m}
              onClose={() => setDialog(null)}
              onDone={refresh}
            />
            <SaveFilterDialog
              open={dialog === "save"}
              workspaceSlug={slug}
              filter={saving}
              onClose={() => setDialog(null)}
              onDone={() => void filters.mutate()}
            />
            <BulkReassignDialog
              open={!!moving}
              workspaceSlug={slug}
              meta={m}
              person={moving}
              onClose={() => setMoving(null)}
              onDone={refresh}
            />
          </>
        )}
      </div>
    </>
  );
}

export default observer(TasksPage);
