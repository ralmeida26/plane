/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { SelectField } from "@makeplane/propel/components/select-field";
import { setToast } from "@plane/blocks/toast";
import { surveysService, surveysSetupKey } from "@/teamos/components/surveys/job";
import { toTeamosError } from "@/teamos/services/api.service";

/**
 * Admin › Set up, "Survey jobs": a module, off until an admin of the workspace turns it on for a project of theirs
 * (test-plane's Surveyor project, SRV); they move it to another project or turn it off here. Everyone who opens the
 * tab sees whether it is on (apps/api/plane/teamos/surveys.py).
 */
export function TeamosSurveysSetup({ workspaceSlug }: { workspaceSlug: string }) {
  const setup = useSWR(surveysSetupKey(workspaceSlug), () => surveysService.setup(workspaceSlug), {
    revalidateOnFocus: false,
  });
  const [choice, setChoice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (setup.error)
    return (
      <p role="alert" className="text-body-sm-regular text-danger-primary">
        Survey jobs could not be read: {toTeamosError(setup.error).message}
      </p>
    );
  const data = setup.data;
  if (!data) return <p className="text-body-sm-regular text-tertiary">Reading survey jobs…</p>;
  const { project } = data;

  const change = (projectId: string | null) => {
    setBusy(true);
    surveysService
      .setUp(workspaceSlug, projectId)
      .then(
        (answer) => {
          setToast({ type: "success", title: projectId ? "Survey jobs on" : "Survey jobs off", message: answer.done });
          setChoice(null);
          return setup.mutate(answer, { revalidate: false });
        },
        (failure) =>
          setToast({
            type: "error",
            title: projectId ? "Survey jobs not turned on" : "Survey jobs not turned off",
            message: toTeamosError(failure).message,
          })
      )
      .finally(() => setBusy(false));
  };

  const others = (data.projects ?? []).filter((p) => p.id !== project?.id);

  return (
    <section aria-labelledby="admin-surveys" className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 id="admin-surveys" className="text-body-md-medium text-primary">
          Survey jobs
        </h2>
        <p className="text-body-sm-regular text-secondary">
          {project
            ? `On, in the ${project.name} project (${project.identifier}): each of its work items is a survey job. A member of the project clocks in on a job, then submits or releases it, from the job's properties; each visit is kept with its times. A survey job has no priority.`
            : "Off. Turned on for a project, each of its work items is a survey job that a member of the project clocks in on, then submits or releases; each visit is kept with its times."}
        </p>
        {project && project.missing.length > 0 && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            The {project.name} project has no state in Plane&apos;s{" "}
            {project.missing.map((group) => `"${group}"`).join(", ")} group: add one in the project&apos;s settings,
            under States, or no job can be clocked in on.
          </p>
        )}
        {project && project.ready && project.starts_in && !project.starts_in.ready && (
          <p className="text-body-sm-regular text-secondary">
            New work items of the {project.name} project start in {project.starts_in.name}, and a job is picked once it
            is in {project.ready}: make {project.ready} the project&apos;s default state, in its settings under States,
            for new jobs to be ready for survey at once.
          </p>
        )}
      </div>
      {data.can_set_up && (
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-64">
            <SelectField<string>
              label={project ? "Move survey jobs to" : "Turn survey jobs on for"}
              size="md"
              placeholder="Choose a project"
              value={choice}
              onValueChange={(value) => setChoice(value)}
              options={others.map((p) => ({ value: p.id, label: `${p.name} (${p.identifier})` }))}
            />
          </div>
          <Button
            variant={project ? "secondary" : "primary"}
            size="md"
            stretch="auto"
            label={project ? "Move survey jobs" : "Turn survey jobs on"}
            disabled={!choice || busy}
            onClick={() => change(choice)}
          />
          {project && (
            <Button
              variant="secondary"
              size="md"
              stretch="auto"
              label="Turn survey jobs off"
              disabled={busy}
              onClick={() => change(null)}
            />
          )}
        </div>
      )}
      {data.can_set_up ? (
        <p className="text-body-xs-regular text-tertiary">
          Turning them off or moving them keeps the work items and their visits; only the buttons and the rule of no
          priority go. The Tasks project cannot hold survey jobs.
        </p>
      ) : (
        <p className="text-body-sm-regular text-secondary">
          Only an admin of the workspace turns survey jobs on or off, and picks their project.
        </p>
      )}
    </section>
  );
}
