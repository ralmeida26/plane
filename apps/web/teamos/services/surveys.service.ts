/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { TTeamosSurveyAnswer, TTeamosSurveyJob, TTeamosSurveysSetup } from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** Survey jobs, a module a company turns on (apps/api/plane/teamos/surveys.py). */
export class TeamosSurveysService extends TeamosAPIService {
  async setup(workspaceSlug: string): Promise<TTeamosSurveysSetup> {
    return this.read<TTeamosSurveysSetup>(`/api/teamos/workspaces/${workspaceSlug}/surveys/setup/`);
  }

  /** Turn survey jobs on for a project, move them, or turn them off (null). */
  async setUp(workspaceSlug: string, projectId: string | null): Promise<TTeamosSurveysSetup> {
    return this.send<TTeamosSurveysSetup>("put", `/api/teamos/workspaces/${workspaceSlug}/surveys/setup/`, {
      project_id: projectId,
    });
  }

  async job(workspaceSlug: string, job: string): Promise<TTeamosSurveyJob> {
    return this.read<TTeamosSurveyJob>(`/api/teamos/workspaces/${workspaceSlug}/surveys/jobs/${job}/`);
  }

  async act(workspaceSlug: string, job: string, action: "pick" | "submit" | "release"): Promise<TTeamosSurveyAnswer> {
    return this.send<TTeamosSurveyAnswer>(
      "post",
      `/api/teamos/workspaces/${workspaceSlug}/surveys/jobs/${job}/${action}/`,
      {}
    );
  }
}
