/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

/**
 * "Survey" in a survey job's properties (Plane's sidebar, on the work item's page and in its peek view): who is
 * on it, its visits with their times, and Clock in, Submit and Release (apps/api/plane/teamos/surveys.py). A
 * marked line in components/issues/issue-detail/sidebar-sections.tsx renders it; it shows nothing when survey jobs
 * are off or the work item is not one. Rebuilt from test-plane's surveyor/survey.sh (pick, submit, release, show).
 */

import { useState } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { ClockOutline, HistoryOutline, UserCircleOutline } from "@makeplane/propel/icons";
import { setToast } from "@plane/blocks/toast";
import { renderFormattedDate, renderFormattedTime } from "@plane/utils";
import { SidebarPropertyListItem } from "@/components/common/layout/sidebar/property-list-item";
import { IssueDetailSidebarGroup } from "@/components/issues/issue-detail/sidebar-group";
import { useIssueDetail } from "@/hooks/store/use-issue-detail";
import { toTeamosError } from "@/teamos/services/api.service";
import { TeamosSurveysService } from "@/teamos/services/surveys.service";
import type { TTeamosSurveyJob, TTeamosSurveyVisit } from "@/teamos/types";

export const surveysService = new TeamosSurveysService();
export const surveysSetupKey = (workspaceSlug: string) => ["TEAMOS_SURVEYS_SETUP", workspaceSlug];

/** 95 → "1h 35m". */
export const inHours = (minutes: number) => `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, "0")}m`;

const ACTIONS = {
  pick: { label: "Clock in", done: "Clocked in", failed: "Not clocked in" },
  submit: { label: "Submit", done: "Submitted", failed: "Not submitted" },
  release: { label: "Release", done: "Released", failed: "Not released" },
} as const;
type TAction = keyof typeof ACTIONS;

const text = "px-2 text-body-xs-regular text-primary";

function Visit({ visit }: { visit: TTeamosSurveyVisit }) {
  const started = new Date(visit.started_at);
  const ended = visit.ended_at ? new Date(visit.ended_at) : null;
  return (
    <li className="flex flex-col">
      <span className="text-body-xs-medium text-primary">
        Visit {visit.number} · {visit.surveyor?.name ?? "someone no longer here"}
      </span>
      <span className="text-body-xs-regular text-secondary">
        {renderFormattedDate(started)} {renderFormattedTime(started)}
        {ended ? `–${renderFormattedTime(ended)}` : ", clocked in"}
        {visit.minutes !== null && ` · ${inHours(visit.minutes)}`}
        {visit.ended_how && ` · ${visit.ended_how}`}
      </span>
    </li>
  );
}

/** Which buttons the person sees: Clock in when no one is, Submit and Release for the visit's surveyor or an admin. */
function actionsFor(job: TTeamosSurveyJob): TAction[] {
  const closed = job.state?.group === "completed" || job.state?.group === "cancelled";
  if (job.open_visit !== null) return job.you.clocked_in || job.you.admin ? ["submit", "release"] : [];
  if (closed || !job.you.member) return [];
  return ["pick"];
}

export function TeamosSurveyJob({
  workspaceSlug,
  projectId,
  issueId,
  disabled,
}: {
  workspaceSlug: string;
  projectId: string;
  issueId: string;
  disabled: boolean;
}) {
  const setup = useSWR(
    workspaceSlug ? surveysSetupKey(workspaceSlug) : null,
    () => surveysService.setup(workspaceSlug),
    {
      revalidateOnFocus: false,
    }
  );
  const isJob = Boolean(setup.data?.project && setup.data.project.id === projectId && issueId);
  const job = useSWR(isJob ? ["TEAMOS_SURVEY_JOB", workspaceSlug, issueId] : null, () =>
    surveysService.job(workspaceSlug, issueId)
  );
  const { fetchIssue, fetchActivities } = useIssueDetail();
  const [busy, setBusy] = useState<TAction | null>(null);
  if (!isJob || !job.data) return null;
  const data = job.data;

  const act = async (action: TAction) => {
    setBusy(action);
    try {
      const answer = await surveysService.act(workspaceSlug, data.id, action);
      await job.mutate(answer.job, { revalidate: false });
      setToast({ type: "success", title: ACTIONS[action].done, message: answer.message });
      await Promise.allSettled([
        fetchIssue(workspaceSlug, projectId, issueId),
        fetchActivities(workspaceSlug, projectId, issueId),
      ]);
    } catch (failure) {
      setToast({ type: "error", title: ACTIONS[action].failed, message: toTeamosError(failure).message });
      await job.mutate();
    } finally {
      setBusy(null);
    }
  };

  const actions = disabled ? [] : actionsFor(data);
  const open = data.visits.find((visit) => visit.number === data.open_visit);

  return (
    <>
      <div className="w-full border-t border-subtle" />
      <IssueDetailSidebarGroup label="Survey">
        <SidebarPropertyListItem icon={UserCircleOutline} label="Surveyor">
          <span className={text}>{data.surveyor?.name ?? "Nobody yet"}</span>
        </SidebarPropertyListItem>
        <SidebarPropertyListItem icon={ClockOutline} label="On survey">
          <span className={text}>
            {open
              ? `Clocked in since ${renderFormattedTime(new Date(open.started_at))} (visit ${open.number})`
              : data.visits.length === 0
                ? "No visits yet"
                : `${inHours(data.minutes_on_survey)} in ${data.visits.length} ${data.visits.length === 1 ? "visit" : "visits"}`}
          </span>
        </SidebarPropertyListItem>
        {data.visits.length > 0 && (
          <SidebarPropertyListItem icon={HistoryOutline} label="Visits">
            <ul aria-label="Visits" className="flex flex-col gap-1 px-2">
              {data.visits.map((visit) => (
                <Visit key={visit.number} visit={visit} />
              ))}
            </ul>
          </SidebarPropertyListItem>
        )}
        {actions.length > 0 && (
          <div className="flex flex-wrap gap-2 py-1">
            {actions.map((action) => (
              <Button
                key={action}
                variant={action === "release" ? "secondary" : "primary"}
                size="sm"
                stretch="auto"
                label={ACTIONS[action].label}
                loading={busy === action}
                disabled={busy !== null}
                onClick={() => void act(action)}
              />
            ))}
          </div>
        )}
      </IssueDetailSidebarGroup>
    </>
  );
}
