/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import { mutate } from "swr";
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { setToast } from "@plane/blocks/toast";
import { TEAMOS_INSTANCE_SETTINGS, saveInstanceSettings, useTeamosWorkspaceLimit } from "@/teamos/workspace-limit";

/**
 * God mode › TeamOS › Workspaces: how many workspaces this installation may hold (0 for no limit). Saved
 * with PATCH /api/teamos/instances/settings/; a refusal shows the server's reason.
 */
export function WorkspaceLimitSetting() {
  const settings = useTeamosWorkspaceLimit();
  const [value, setValue] = useState("");
  const [saving, setSaving] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);

  useEffect(() => {
    if (settings) setValue(String(settings.workspace_limit));
  }, [settings]);

  const save = async () => {
    setSaving(true);
    setRefusal(null);
    try {
      // A whole number goes as a number; anything else as typed, and the server says why it is refused.
      const limit = /^\d+$/.test(value.trim()) ? Number(value.trim()) : value;
      const saved = await saveInstanceSettings({ workspace_limit: limit });
      await mutate(TEAMOS_INSTANCE_SETTINGS, saved, { revalidate: false });
      setToast({ type: "success", title: "Saved", message: "The workspace limit is saved." });
    } catch (error) {
      setRefusal(error instanceof Error ? error.message : String(error));
    } finally {
      setSaving(false);
    }
  };

  const count = settings?.workspaces ?? 0;
  return (
    <section aria-labelledby="teamos-workspaces" className="flex flex-col gap-4 py-4">
      <div className="flex flex-col gap-1">
        <h2 id="teamos-workspaces" className="text-body-md-medium text-primary">
          Workspaces
        </h2>
        <p className="max-w-2xl text-body-sm-regular text-secondary">
          Each company works in its own installation, in one workspace unless you allow more. Workspaces are created
          here in God mode (
          <Link href="/workspace" className="text-accent-primary hover:underline">
            Workspaces
          </Link>
          ); Plane&apos;s setting there, &quot;Prevent anyone else from creating a workspace&quot;, is on from the first
          start of a TeamOS installation. Workspaces already there stay when the limit is lower.
        </p>
      </div>
      {settings && (
        <div className="flex max-w-md flex-col gap-3">
          <InputField
            size="md"
            orientation="vertical"
            label="Most workspaces in this installation"
            description={`0 for no limit. This installation has ${count} workspace${count === 1 ? "" : "s"}.`}
            type="text"
            inputMode="numeric"
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
          {settings.reached && (
            <p role="status" className="text-body-sm-regular text-secondary">
              {settings.message}
            </p>
          )}
          {refusal && (
            <p role="alert" className="text-body-sm-regular text-danger-primary">
              The limit was not saved: {refusal}
            </p>
          )}
          <div>
            <Button
              variant="primary"
              size="sm"
              stretch="auto"
              label="Save"
              loading={saving}
              disabled={saving || value === String(settings.workspace_limit)}
              onClick={() => void save()}
            />
          </div>
        </div>
      )}
    </section>
  );
}
