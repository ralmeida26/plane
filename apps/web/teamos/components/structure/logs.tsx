/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { renderFormattedDate, renderFormattedTime } from "@plane/utils";
import { useTeamosAudit } from "@/teamos/hooks/use-teamos";
import { CHART_LOG_PAGE } from "@/teamos/store/audit.store";
import { toTeamosError } from "@/teamos/services/api.service";
import { StructureTable, cell } from "./common";

/**
 * Structure › Logs: the changes to the org chart, newest first, from the audit trail (area "chart"), for
 * the instance admin, who alone edits the chart. Rebuilt from test-plane's Logs part (static/org.html, auditSection).
 */
export const StructureLogs = observer(function StructureLogs({ workspaceSlug }: { workspaceSlug: string }) {
  const { getChartLog, getError, fetchChartLog } = useTeamosAudit();
  // Read again each time the tab opens, so a change just made is in it.
  useSWR(workspaceSlug ? `TEAMOS_CHART_LOG_${workspaceSlug}` : null, () => fetchChartLog(workspaceSlug), {
    revalidateOnFocus: false,
  });
  const log = getChartLog(workspaceSlug);
  const error = getError(workspaceSlug);
  const [reading, setReading] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);

  const older = async () => {
    setReading(true);
    setMoreError(null);
    try {
      await fetchChartLog(workspaceSlug, true);
    } catch (failure) {
      setMoreError(toTeamosError(failure).message);
    } finally {
      setReading(false);
    }
  };

  return (
    <section aria-labelledby="structure-logs" className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 id="structure-logs" className="text-body-md-medium text-primary">
          Logs
        </h2>
        <p className="max-w-2xl text-body-sm-regular text-secondary">
          The changes to the org chart, newest first: who made each one, and when. &quot;System&quot; is TeamOS itself,
          for example a planned role change made on its day.
        </p>
      </div>
      {!log && error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          The changes could not be read: {error.message}
        </p>
      )}
      {!log && !error && <p className="text-body-sm-regular text-tertiary">Reading the changes…</p>}
      {log && (
        <>
          <StructureTable head={["When", "Who", "Change"]} empty="No changes yet.">
            {log.entries.map((entry) => (
              <tr key={entry.id}>
                <td className={`${cell} whitespace-nowrap`}>
                  {renderFormattedDate(entry.at)} {renderFormattedTime(entry.at)}
                </td>
                <td className={cell}>{entry.actor.name}</td>
                <td className={cell}>{entry.summary}</td>
              </tr>
            ))}
          </StructureTable>
          {moreError && (
            <p role="alert" className="text-body-sm-regular text-danger-primary">
              The older changes could not be read: {moreError}
            </p>
          )}
          {log.next_before && (
            <div>
              <Button
                variant="secondary"
                size="sm"
                stretch="auto"
                label={`Show ${CHART_LOG_PAGE} older changes`}
                loading={reading}
                onClick={() => void older()}
              />
            </div>
          )}
        </>
      )}
    </section>
  );
});
