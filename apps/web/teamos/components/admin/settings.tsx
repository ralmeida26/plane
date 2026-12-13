/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { setToast } from "@plane/blocks/toast";
import { plural } from "@/teamos/components/structure/common";
import { adminService } from "@/teamos/services/admin.service";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosWorkspaceSetting } from "@/teamos/types";

/** The settings by what they are about, as test-plane's Admin page grouped them; a setting of no group is under Other. */
const GROUPS: [string, string, string[]][] = [
  ["Org chart", "What the org chart pages call a step of the ladder.", ["level_term"]],
  [
    "Tasks",
    "How many open tasks one person carries, and what the scheduled rules do with late and closed tasks.",
    ["open_task_limit", "escalation_days", "archive_days"],
  ],
  [
    "Retention",
    "How long TeamOS keeps what grows every day; older rows are removed once a day. Plane's own logs keep their own times.",
    ["notification_days", "delivery_days", "audit_days"],
  ],
];

const shown = (value: string | number) => (typeof value === "string" ? `"${value}"` : String(value));

/**
 * Admin › Settings: the workspace's settings (workspace_settings.py), by group, each with its help, its default
 * and "Back to default". "Save changes" sends the ones changed; the server saves them in one go or none.
 */
export function AdminSettings({ workspaceSlug }: { workspaceSlug: string }) {
  const read = useSWR(["TEAMOS_SETTINGS", workspaceSlug], () => adminService.settings(workspaceSlug), {
    revalidateOnFocus: false,
  });
  /** key -> what is typed, while it differs from what is saved. */
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (read.error)
    return (
      <p role="alert" className="text-body-sm-regular text-danger-primary">
        The settings could not be read: {toTeamosError(read.error).message}
      </p>
    );
  const data = read.data;
  if (!data) return <p className="text-body-sm-regular text-tertiary">Reading the settings…</p>;

  const valueOf = (setting: TTeamosWorkspaceSetting) => typed[setting.key] ?? String(setting.value);
  const changed = data.settings.filter((setting) => valueOf(setting) !== String(setting.value));
  const grouped = new Set(GROUPS.flatMap(([, , keys]) => keys));
  const groups: [string, string | null, TTeamosWorkspaceSetting[]][] = [
    ...GROUPS.map(([title, text, keys]): [string, string, TTeamosWorkspaceSetting[]] => [
      title,
      text,
      data.settings.filter((setting) => keys.includes(setting.key)),
    ]),
    ["Other", null, data.settings.filter((setting) => !grouped.has(setting.key))],
  ];

  const save = async () => {
    setSaving(true);
    setError(null);
    const values = Object.fromEntries(
      changed.map((setting) => {
        const text = valueOf(setting).trim();
        // A number field sends a number when it is one, so the server can say what is wrong with anything else.
        const value = setting.kind === "int" && /^-?\d+$/.test(text) ? Number(text) : text;
        return [setting.key, value];
      })
    );
    try {
      const answer = await adminService.saveSettings(workspaceSlug, values);
      await read.mutate(answer, { revalidate: false });
      setTyped({});
      const labels = answer.changed.map((key) => answer.settings.find((s) => s.key === key)?.label ?? key);
      setToast(
        labels.length
          ? { type: "success", title: `Saved ${plural(labels.length, "setting")}`, message: labels.join("; ") }
          : { type: "info", title: "Nothing changed." }
      );
    } catch (failure) {
      setError(toTeamosError(failure).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <section aria-labelledby="admin-settings" className="flex max-w-3xl flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 id="admin-settings" className="text-body-md-medium text-primary">
          Settings
        </h2>
        <p className="text-body-sm-regular text-secondary">
          The words, limits and thresholds the pages and the scheduled rules use in this workspace. A setting that was
          never changed has its default.
        </p>
      </div>
      {!data.can_edit && (
        <p className="rounded-md border border-subtle bg-layer-1 px-3 py-2 text-body-sm-regular text-secondary">
          You can read the settings but not change them: only an admin of the workspace, or a role that may manage the
          company set-up, changes them.
        </p>
      )}
      <form
        className="flex flex-col gap-5"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        {groups
          .filter(([, , list]) => list.length > 0)
          .map(([title, text, list]) => (
            <fieldset key={title} className="flex flex-col gap-3 rounded-md border border-subtle p-4">
              <legend className="px-1 text-body-sm-medium text-primary">{title}</legend>
              {text && <p className="text-body-xs-regular text-tertiary">{text}</p>}
              {list.map((setting) => {
                const value = valueOf(setting);
                const isDefault = value === String(setting.default);
                return (
                  <div key={setting.key} className="flex flex-wrap items-end gap-3">
                    <div className="max-w-md min-w-64 flex-1">
                      <InputField
                        size="md"
                        orientation="vertical"
                        name={setting.key}
                        type={setting.kind === "int" ? "number" : "text"}
                        label={setting.label}
                        description={
                          data.can_edit && !setting.editable && setting.admin_only
                            ? `${setting.help} Default: ${shown(setting.default)}. ${setting.admin_only}`
                            : `${setting.help} Default: ${shown(setting.default)}.`
                        }
                        value={value}
                        disabled={!setting.editable}
                        onChange={(event) => setTyped((now) => ({ ...now, [setting.key]: event.target.value }))}
                      />
                    </div>
                    {setting.editable && !isDefault && (
                      <Button
                        variant="ghost"
                        size="sm"
                        stretch="auto"
                        label="Back to default"
                        aria-label={`Back to default: ${setting.label}`}
                        onClick={() => setTyped((now) => ({ ...now, [setting.key]: String(setting.default) }))}
                      />
                    )}
                    {value !== String(setting.value) && (
                      <span className="text-body-xs-medium text-accent-primary">Not saved yet</span>
                    )}
                  </div>
                );
              })}
            </fieldset>
          ))}
        {error && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            {error}
          </p>
        )}
        {data.can_edit && (
          <div>
            <Button
              type="submit"
              variant="primary"
              size="md"
              stretch="auto"
              label="Save changes"
              loading={saving}
              disabled={changed.length === 0}
            />
          </div>
        )}
      </form>
    </section>
  );
}
