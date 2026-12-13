/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type {
  TTeamosDashboard,
  TTeamosDashboardDetail,
  TTeamosDashboardInput,
  TTeamosDashboards,
  TTeamosWidget,
  TTeamosWidgetData,
  TTeamosWidgetInput,
} from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** Dashboards made of widgets (dashboards.py), and what each widget counts for the person looking (widgets.py). */
export class TeamosDashboardsService extends TeamosAPIService {
  private base(workspaceSlug: string) {
    return `/api/teamos/workspaces/${workspaceSlug}/dashboards/`;
  }

  async list(workspaceSlug: string): Promise<TTeamosDashboards> {
    return this.read<TTeamosDashboards>(this.base(workspaceSlug));
  }

  async add(workspaceSlug: string, input: TTeamosDashboardInput): Promise<{ dashboard: TTeamosDashboard }> {
    return this.send("post", this.base(workspaceSlug), input);
  }

  async detail(workspaceSlug: string, dashboardId: string): Promise<TTeamosDashboardDetail> {
    return this.read<TTeamosDashboardDetail>(`${this.base(workspaceSlug)}${dashboardId}/`);
  }

  async change(
    workspaceSlug: string,
    dashboardId: string,
    input: TTeamosDashboardInput
  ): Promise<{ dashboard: TTeamosDashboard }> {
    return this.send("patch", `${this.base(workspaceSlug)}${dashboardId}/`, input);
  }

  async remove(workspaceSlug: string, dashboardId: string): Promise<{ done: string }> {
    return this.send("delete", `${this.base(workspaceSlug)}${dashboardId}/`);
  }

  async addWidget(
    workspaceSlug: string,
    dashboardId: string,
    input: TTeamosWidgetInput
  ): Promise<{ widget: TTeamosWidget }> {
    return this.send("post", `${this.base(workspaceSlug)}${dashboardId}/widgets/`, input);
  }

  async changeWidget(
    workspaceSlug: string,
    dashboardId: string,
    widgetId: string,
    input: TTeamosWidgetInput
  ): Promise<{ widget: TTeamosWidget }> {
    return this.send("patch", `${this.base(workspaceSlug)}${dashboardId}/widgets/${widgetId}/`, input);
  }

  async removeWidget(workspaceSlug: string, dashboardId: string, widgetId: string): Promise<{ done: string }> {
    return this.send("delete", `${this.base(workspaceSlug)}${dashboardId}/widgets/${widgetId}/`);
  }

  async widgetData(workspaceSlug: string, dashboardId: string, widgetId: string): Promise<TTeamosWidgetData> {
    return this.read<TTeamosWidgetData>(`${this.base(workspaceSlug)}${dashboardId}/widgets/${widgetId}/data/`);
  }
}

export const dashboardsService = new TeamosDashboardsService();
