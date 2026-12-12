/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { action, makeObservable, observable, runInAction } from "mobx";
import { computedFn } from "mobx-utils";
import { TeamosApiError, toTeamosError } from "@/teamos/services/api.service";
import { TeamosPeopleService } from "@/teamos/services/people.service";
import type { TTeamosChart, TTeamosPeople, TTeamosPersonReview, TTeamosProfile } from "@/teamos/types";

export interface ITeamosPeopleStore {
  /** workspace slug -> the people in its chart */
  peopleMap: Record<string, TTeamosPeople>;
  /** person id -> their profile */
  profileMap: Record<string, TTeamosProfile>;
  /** workspace slug -> its chart of today (My chart) */
  chartMap: Record<string, TTeamosChart>;
  /** a workspace slug, "chart:" and a slug, or a person id -> why it could not be read */
  errorMap: Record<string, TeamosApiError>;
  getChart: (workspaceSlug: string) => TTeamosChart | undefined;
  getPeople: (workspaceSlug: string) => TTeamosPeople | undefined;
  getProfile: (personId: string) => TTeamosProfile | undefined;
  getError: (key: string) => TeamosApiError | undefined;
  fetchPeople: (workspaceSlug: string) => Promise<TTeamosPeople>;
  fetchProfile: (workspaceSlug: string, personId: string) => Promise<TTeamosProfile>;
  fetchChart: (workspaceSlug: string) => Promise<TTeamosChart>;
  /** The review step: where the person lands and who their manager will be. Saves nothing. */
  review: (workspaceSlug: string, personId: string | null, data: object) => Promise<TTeamosPersonReview>;
  /**
   * Adds someone (personId null) or changes them, keeps the profile the server answers with, and reads
   * the list again. A refusal is thrown as a TeamosApiError with the reason; nothing changes.
   */
  save: (workspaceSlug: string, personId: string | null, data: object) => Promise<TTeamosProfile>;
  /** Cancels someone's planned role change; as save(). */
  cancelPlannedMove: (workspaceSlug: string, personId: string) => Promise<TTeamosProfile>;
}

export class TeamosPeopleStore implements ITeamosPeopleStore {
  peopleMap: Record<string, TTeamosPeople> = {};
  profileMap: Record<string, TTeamosProfile> = {};
  chartMap: Record<string, TTeamosChart> = {};
  errorMap: Record<string, TeamosApiError> = {};
  service = new TeamosPeopleService();

  constructor() {
    makeObservable(this, {
      peopleMap: observable,
      profileMap: observable,
      chartMap: observable,
      errorMap: observable,
      fetchChart: action,
      fetchPeople: action,
      fetchProfile: action,
      save: action,
      cancelPlannedMove: action,
    });
  }

  getPeople = computedFn((workspaceSlug: string) => this.peopleMap[workspaceSlug]);

  getProfile = computedFn((personId: string) => this.profileMap[personId]);

  getChart = computedFn((workspaceSlug: string) => this.chartMap[workspaceSlug]);

  getError = computedFn((key: string) => this.errorMap[key]);

  private async keep<T>(key: string, read: () => Promise<T>, put: (value: T) => void): Promise<T> {
    try {
      const value = await read();
      runInAction(() => {
        put(value);
        delete this.errorMap[key];
      });
      return value;
    } catch (error) {
      const failure = toTeamosError(error);
      runInAction(() => {
        this.errorMap[key] = failure;
      });
      throw failure;
    }
  }

  fetchPeople = async (workspaceSlug: string) =>
    this.keep(
      workspaceSlug,
      () => this.service.getPeople(workspaceSlug),
      (people) => {
        this.peopleMap[workspaceSlug] = people;
      }
    );

  fetchProfile = async (workspaceSlug: string, personId: string) =>
    this.keep(
      personId,
      () => this.service.getProfile(workspaceSlug, personId),
      (profile) => {
        this.profileMap[personId] = profile;
      }
    );

  fetchChart = async (workspaceSlug: string) =>
    this.keep(
      `chart:${workspaceSlug}`,
      () => this.service.getChart(workspaceSlug),
      (chart) => {
        this.chartMap[workspaceSlug] = chart;
      }
    );

  review = async (workspaceSlug: string, personId: string | null, data: object) =>
    this.service.review(workspaceSlug, personId, data);

  save = async (workspaceSlug: string, personId: string | null, data: object) =>
    this.keepSaved(
      workspaceSlug,
      personId
        ? await this.service.changePerson(workspaceSlug, personId, data)
        : await this.service.addPerson(workspaceSlug, data)
    );

  cancelPlannedMove = async (workspaceSlug: string, personId: string) =>
    this.keepSaved(workspaceSlug, await this.service.cancelPlannedMove(workspaceSlug, personId));

  private keepSaved = async (workspaceSlug: string, profile: TTeamosProfile) => {
    runInAction(() => {
      this.profileMap[profile.person.id] = profile;
    });
    // The list shows the change too; a failure to read it again leaves the saved change in place.
    await this.fetchPeople(workspaceSlug).catch(() => undefined);
    return profile;
  };
}
