/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { observer } from "mobx-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { PageHead } from "@/components/core/page-title";
import { ChartModel } from "@/teamos/components/chart/chart-model";
import { ChartTree } from "@/teamos/components/chart/chart-tree";
import { useTeamosPeople } from "@/teamos/hooks/use-teamos";

/** ?up= and ?down=: a count of levels, 1 when not given. */
const levels = (value: string | null) => {
  const n = Number.parseInt(value ?? "", 10);
  return Number.isFinite(n) && n >= 0 ? n : 1;
};

/**
 * /:workspaceSlug/teamos/chart: My chart, the org chart of today from where the reader is: their managers
 * above, their reports below. A person's name centres the chart on them. ?focus=<person id>&up=<n>&down=<n>
 * is what is shown, so a view has its own address. Rebuilt from test-plane's static/org.html (My chart).
 */
function ChartPage() {
  const { workspaceSlug } = useParams();
  const slug = workspaceSlug?.toString() ?? "";
  const router = useRouter();
  const searchParams = useSearchParams();
  const { getChart, getError, fetchChart } = useTeamosPeople();
  useSWR(slug ? `TEAMOS_CHART_${slug}` : null, () => fetchChart(slug), { revalidateOnFocus: false });
  const chart = getChart(slug);
  const error = getError(`chart:${slug}`);

  const model = chart ? new ChartModel(chart) : null;
  const asked = searchParams.get("focus");
  const me = chart?.me_id ?? null;
  const focus = model ? (model.byId.get(asked ?? "") ?? model.byId.get(me ?? "") ?? model.top()) : null;
  const up = Math.min(levels(searchParams.get("up")), focus && model ? model.managersAbove(focus.id).length : 0);
  const down = levels(searchParams.get("down"));
  const top = focus && model ? (model.managersAbove(focus.id).slice(0, up).at(-1) ?? focus) : null;
  const deepest = top && model ? model.depthBelow(top.id) : 0;
  // Centred on me as a name of mine would centre it: one level up (when I have a manager), one down.
  const onMe = !!me && focus?.id === me && up === Math.min(1, model?.managersAbove(me).length ?? 0) && down === 1;

  const show = (next: { focus: string; up: number; down: number }) =>
    router.push(`/${slug}/teamos/chart/?focus=${next.focus}&up=${next.up}&down=${next.down}`);
  const centre = (personId: string) => show({ focus: personId, up: 1, down: 1 });

  return (
    <>
      <PageHead title="My chart" />
      <div className="flex size-full flex-col gap-6 overflow-y-auto p-6">
        <div className="flex flex-col gap-2">
          <h1 className="text-h4-semibold text-primary">My chart</h1>
          <p className="max-w-2xl text-body-sm-regular text-secondary">
            Who reports to whom today, from where you are: your manager above you, your reports below. A name centres
            the chart on that person.
          </p>
        </div>
        {!chart && error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            The org chart could not be read: {error.message}
          </p>
        )}
        {!chart && !error && <p className="text-body-sm-regular text-tertiary">Reading the org chart…</p>}
        {chart && model && !focus && (
          <p className="text-body-sm-regular text-secondary">
            Nobody is in the org chart yet.
            {chart.can_edit && (
              <>
                {" "}
                <Link href={`/${slug}/teamos/people/`} className="text-accent-primary hover:underline">
                  Add people on the People page.
                </Link>
              </>
            )}
          </p>
        )}
        {chart && model && focus && (
          <>
            {!me && (
              <p role="status" className="max-w-2xl text-body-sm-regular text-secondary">
                You are not in the org chart, so it is shown from the top. Whoever keeps the chart can add you.
              </p>
            )}
            {asked && asked !== focus.id && (
              <p role="status" className="max-w-2xl text-body-sm-regular text-secondary">
                The person in this address is not in the org chart today.
              </p>
            )}
            <div className="flex flex-wrap items-center gap-2" role="toolbar" aria-label="Move around the chart">
              <Button
                variant="secondary"
                size="sm"
                stretch="auto"
                label="Centre on me"
                disabled={!me || onMe}
                onClick={() => me && centre(me)}
              />
              <Button
                variant="secondary"
                size="sm"
                stretch="auto"
                label="View up"
                disabled={up >= model.managersAbove(focus.id).length}
                onClick={() => show({ focus: focus.id, up: up + 1, down })}
              />
              <Button
                variant="secondary"
                size="sm"
                stretch="auto"
                label="View down"
                disabled={up + down >= deepest}
                onClick={() => show({ focus: focus.id, up, down: down + 1 })}
              />
            </div>
            <div className="overflow-x-auto">
              <ChartTree
                workspaceSlug={slug}
                model={model}
                focus={focus}
                up={up}
                down={down}
                meId={me}
                onCentre={centre}
              />
            </div>
          </>
        )}
      </div>
    </>
  );
}

export default observer(ChartPage);
