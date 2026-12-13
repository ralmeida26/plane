/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import type { ReactNode } from "react";
import Link from "next/link";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { SelectField } from "@makeplane/propel/components/select-field";
import { setToast } from "@plane/blocks/toast";
import { renderFormattedTime } from "@plane/utils";
import { plural } from "@/teamos/components/structure/common";
import { tasksService } from "@/teamos/components/tasks/common";
import { TeamosSurveysSetup } from "@/teamos/components/surveys/setup";
import { adminService } from "@/teamos/services/admin.service";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosRulesRun } from "@/teamos/types";

const upper = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** Names, the first eight and how many more. */
const shown = (names: string[]) =>
  names.length > 8 ? `${names.slice(0, 8).join(", ")} and ${names.length - 8} more` : names.join(", ");

/** A line of the checklist: done or not, with what it says. */
function Check({ done, title, children }: { done: boolean; title: string; children: ReactNode }) {
  return (
    <li aria-label={title} className="flex gap-3 rounded-md border border-subtle px-3 py-2">
      <span
        aria-hidden
        className={`mt-0.5 shrink-0 text-body-sm-medium ${done ? "text-success-primary" : "text-danger-primary"}`}
      >
        {done ? "✓" : "✗"}
      </span>
      <div className="flex flex-col gap-1">
        <span className="text-body-sm-medium text-primary">
          {title}: {done ? "ready" : "not ready"}
        </span>
        <div className="text-body-sm-regular text-secondary">{children}</div>
      </div>
    </li>
  );
}

/**
 * Admin › Set up: is the workspace ready for tasks (admin.py). The Tasks project and its states, who of the org
 * chart is a member of it; an admin of the workspace picks or changes the project here; survey jobs, on or off and
 * in which project (surveys/setup.tsx); "Run the rules now" runs the scheduled rules at once. Rebuilt from test-plane's "Set up" tab (static/admin.html).
 */
export function AdminSetup({ workspaceSlug }: { workspaceSlug: string }) {
  const setup = useSWR(["TEAMOS_ADMIN_SETUP", workspaceSlug], () => adminService.setup(workspaceSlug), {
    revalidateOnFocus: false,
  });
  const data = setup.data;
  const projects = useSWR(data?.can_pick ? ["TEAMOS_TASKS_PROJECT", workspaceSlug] : null, () =>
    tasksService.project(workspaceSlug)
  );
  const [choice, setChoice] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [run, setRun] = useState<{ at: Date; answer: TTeamosRulesRun } | null>(null);

  if (setup.error)
    return (
      <p role="alert" className="text-body-sm-regular text-danger-primary">
        The set-up could not be read: {toTeamosError(setup.error).message}
      </p>
    );
  if (!data) return <p className="text-body-sm-regular text-tertiary">Reading the set-up…</p>;
  const { project, states, people } = data;
  const ready = Boolean(project) && states.ready;

  const pick = () => {
    if (!choice) return;
    tasksService.pickProject(workspaceSlug, choice).then(
      (answer) => {
        setToast({ type: "success", title: "Picked the Tasks project", message: answer.done || undefined });
        return setup.mutate();
      },
      (failure) => setToast({ type: "error", title: "Not picked", message: toTeamosError(failure).message })
    );
  };

  const runRules = () => {
    setRunning(true);
    tasksService
      .runRules(workspaceSlug)
      .then(
        (answer) => {
          setRun({ at: new Date(), answer });
          if (answer.failed.length > 0)
            setToast({
              type: "error",
              title: "Some rules did not run",
              message: [answer.summary, ...answer.failed].join(" "),
            });
          else setToast({ type: "success", title: "Ran the rules.", message: answer.summary });
          return setup.mutate();
        },
        (failure) =>
          setToast({ type: "error", title: "The rules did not run", message: toTeamosError(failure).message })
      )
      .finally(() => setRunning(false));
  };

  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <section aria-labelledby="admin-setup" className="flex flex-col gap-3">
        <div className="flex flex-col gap-1">
          <h2 id="admin-setup" className="text-body-md-medium text-primary">
            Tasks in this workspace
          </h2>
          <p className="text-body-sm-regular text-secondary">
            {ready
              ? "Tasks are set up in this workspace."
              : project
                ? "Tasks work in this workspace once the set-up is complete."
                : "Tasks are not set up in this workspace yet."}
          </p>
        </div>
        <ul className="flex flex-col gap-2">
          <Check done={Boolean(project)} title="Tasks project">
            {project
              ? `The ${project.name} project (${project.identifier}) holds the tasks: each task is one of its work items.`
              : "There is no Tasks project yet: an admin of the workspace picks one below."}
          </Check>
          <Check done={states.ready} title="States">
            {!project && "They come with the project: Plane gives a new project a state in each group."}
            {project && states.ready && "The project has a state in each of Plane's five groups."}
            {project && !states.ready && (
              <>
                The project has no state in Plane&apos;s {states.missing.map((group) => `"${group}"`).join(", ")} group:
                add one in{" "}
                <Link
                  href={`/${workspaceSlug}/settings/projects/${project.id}/states`}
                  className="text-accent-primary hover:underline"
                >
                  the project&apos;s settings, under States
                </Link>
                . Tasks cannot be made until every group has one.
              </>
            )}
          </Check>
          <Check
            done={Boolean(project) && people.not_members.length === 0 && people.without_login.length === 0}
            title="Project members"
          >
            {!project && "Nobody yet: there is no Tasks project."}
            {project && people.in_chart === 0 && "Nobody is in the org chart yet."}
            {project && people.in_chart > 0 && (
              <>
                {plural(people.members, "person", "people")} of the org chart{" "}
                {people.members === 1 ? "is a member" : "are members"} of the project.
                {people.not_members.length > 0 && (
                  <>
                    {" "}
                    Not yet: {shown(people.not_members)}. The rules add them within five minutes, or now with &quot;Run
                    the rules now&quot; (a guest of the workspace is never added).
                  </>
                )}
                {people.without_login.length > 0 && (
                  <>
                    {" "}
                    No login, so no task can be theirs: {shown(people.without_login)}. Link them to a member of the
                    workspace on the People page.
                  </>
                )}
              </>
            )}
          </Check>
        </ul>
        {data.can_pick && projects.data?.projects && (
          <div className="flex flex-wrap items-end gap-3">
            <div className="min-w-64">
              <SelectField<string>
                label={project ? "Change the Tasks project" : "Tasks project"}
                size="md"
                placeholder="Choose a project"
                value={choice}
                onValueChange={(value) => setChoice(value)}
                options={projects.data.projects.map((p) => ({ value: p.id, label: `${p.name} (${p.identifier})` }))}
              />
            </div>
            <Button
              variant={project ? "secondary" : "primary"}
              size="md"
              stretch="auto"
              label="Make it the Tasks project"
              disabled={!choice}
              onClick={pick}
            />
          </div>
        )}
        {data.can_pick && (
          <p className="text-body-xs-regular text-tertiary">
            Making a project the Tasks project makes every member of the workspace (not guests) a member of it. A
            project picked before keeps the tasks it has.
          </p>
        )}
        {!data.can_pick && !project && (
          <p className="text-body-sm-regular text-secondary">Only an admin of the workspace picks the Tasks project.</p>
        )}
      </section>

      <TeamosSurveysSetup workspaceSlug={workspaceSlug} />

      <section aria-labelledby="admin-rules" className="flex flex-col gap-3">
        <div className="flex flex-col gap-1">
          <h2 id="admin-rules" className="text-body-md-medium text-primary">
            Scheduled rules
          </h2>
          <p className="text-body-sm-regular text-secondary">
            Every five minutes TeamOS runs these by itself. &quot;Run the rules now&quot; runs them at once instead of
            waiting.
          </p>
        </div>
        <ul className="list-disc pl-5 text-body-sm-regular text-secondary">
          {data.rules.map((name) => {
            const result = run?.answer.ran[name];
            return (
              <li key={name}>
                {upper(name)}
                {run && typeof result === "number" && <span className="text-tertiary"> · {result}</span>}
                {run && typeof result === "string" && <span className="text-danger-primary"> · {result}</span>}
              </li>
            );
          })}
        </ul>
        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant="secondary"
            size="md"
            stretch="auto"
            label="Run the rules now"
            loading={running}
            disabled={!ready}
            onClick={runRules}
          />
          {!ready && (
            <span className="text-body-sm-regular text-tertiary">
              Tasks are not set up yet: the rules need the Tasks project.
            </span>
          )}
          {run && (
            <span className="text-body-sm-regular text-secondary">
              Ran the rules at {renderFormattedTime(run.at)}: {run.answer.summary}
            </span>
          )}
        </div>
      </section>
    </div>
  );
}
