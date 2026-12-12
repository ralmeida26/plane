/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { Badge } from "@makeplane/propel/components/badge";
import { Button } from "@makeplane/propel/components/button";
import {
  Dialog,
  DialogActions,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogHeading,
  DialogMain,
  DialogTitle,
} from "@makeplane/propel/components/dialog";
import { TextAreaField } from "@makeplane/propel/components/text-area-field";
import { setToast } from "@plane/blocks/toast";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TTeamosTaskDetail, TTeamosTaskLink, TTeamosTasksMeta } from "@/teamos/types";
import { GROUP_LABELS, PRIORITY_LABELS, day, tasksService } from "./common";
import { ChangeTaskDialog, HandOverDialog } from "./task-dialogs";

type TPanelProps = {
  workspaceSlug: string;
  meta: TTeamosTasksMeta;
  taskId: string | null;
  onOpen: (taskId: string) => void;
  onClose: () => void;
  /** After a change: the lists are read again. */
  onChanged: () => void;
};

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-caption-md-regular text-tertiary">{label}</dt>
      <dd className="text-body-sm-regular text-primary">{children}</dd>
    </div>
  );
}

function TaskLinks({ links, onOpen }: { links: TTeamosTaskLink[]; onOpen: (id: string) => void }) {
  return (
    <ul className="flex flex-col gap-1">
      {links.map((link) => (
        <li key={link.id} className="flex flex-wrap items-center gap-2 text-body-sm-regular">
          {link.can_open ? (
            <button type="button" className="text-accent-primary hover:underline" onClick={() => onOpen(link.id)}>
              {link.key} {link.name}
            </button>
          ) : (
            <span>
              {link.key} {link.name}
            </span>
          )}
          <span className="text-tertiary">
            {link.state.name}
            {link.owner_name ? `, ${link.owner_name}` : ", in the queue"}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** One task: what it is, what the signed-in person may do with it, and its comments. */
export function TaskPanel({ workspaceSlug, meta, taskId, onOpen, onClose, onChanged }: TPanelProps) {
  const key = taskId ? ["TEAMOS_TASK", workspaceSlug, taskId] : null;
  const { data, error, mutate } = useSWR(key, () => tasksService.detail(workspaceSlug, taskId!), {
    revalidateOnFocus: false,
  });
  const [dialog, setDialog] = useState<"change" | "hand" | "queue" | null>(null);
  const [comment, setComment] = useState("");
  /** The action under way ("comment", "take", "release", "restore"), whose button spins. */
  const [busy, setBusy] = useState<string | null>(null);

  const saved = (detail: TTeamosTaskDetail) => {
    void mutate(detail, { revalidate: false });
    onChanged();
  };
  const act = async (what: string, call: () => Promise<TTeamosTaskDetail>, done: string, refused: string) => {
    setBusy(what);
    try {
      saved(await call());
      setToast({ type: "success", title: done });
    } catch (failure) {
      setToast({ type: "error", title: refused, message: toTeamosError(failure).message });
    } finally {
      setBusy(null);
    }
  };

  const task = data?.task;
  const mine = task?.owner_user_id === meta.me.user_id;
  const mayQueue = !!task?.owner_user_id && (mine || !!data?.can_run_queue);
  const mayHand = !!task && task.open && !task.is_parent && !task.archived && (mine || !!data?.can_run_queue);

  return (
    <Dialog
      open={!!taskId}
      onOpenChange={(isOpen) => {
        if (!isOpen) onClose();
      }}
    >
      <DialogContent size="lg">
        <DialogMain>
          <DialogHeader>
            <DialogHeading>
              <DialogTitle>{task ? `${task.key} ${task.name}` : "Task"}</DialogTitle>
            </DialogHeading>
          </DialogHeader>
          <DialogBody tabIndex={0}>
            {error && (
              <p role="alert" className="text-body-sm-regular text-danger-primary">
                The task could not be read: {toTeamosError(error).message}
              </p>
            )}
            {!data && !error && <p className="text-body-sm-regular text-tertiary">Reading the task…</p>}
            {data && task && (
              <div className="flex flex-col gap-5">
                <div className="flex flex-wrap gap-2">
                  <Badge
                    variant="neutral"
                    size="sm"
                    label={
                      task.state.name === GROUP_LABELS[task.state.group]
                        ? task.state.name
                        : `${task.state.name} (${GROUP_LABELS[task.state.group]})`
                    }
                  />
                  {task.is_parent && <Badge variant="neutral" size="sm" label="Record" />}
                  {task.overdue && <Badge variant="danger" size="sm" label="Overdue" />}
                  {task.archived && <Badge variant="neutral" size="sm" label="Archived" />}
                  {task.moved && <Badge variant="warning" size="sm" label="Owner moved: waiting to be released" />}
                </div>
                <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                  <Fact label="Owner">{task.owner?.name ?? `Nobody: in the ${task.department_name ?? ""} queue`}</Fact>
                  <Fact label="Department">{task.department?.name ?? "—"}</Fact>
                  <Fact label="Type">{task.type?.name ?? "—"}</Fact>
                  <Fact label="Priority">{PRIORITY_LABELS[task.priority] ?? task.priority}</Fact>
                  <Fact label="Start date">{day(task.start_date)}</Fact>
                  <Fact label="Deadline">{day(task.deadline)}</Fact>
                  {task.values.map((value) => (
                    <Fact key={value.field_id} label={value.label}>
                      {value.text || "—"}
                    </Fact>
                  ))}
                </dl>
                {data.parent && (
                  <section aria-label="Its record" className="flex flex-col gap-1">
                    <h3 className="text-body-sm-medium text-primary">Record</h3>
                    <TaskLinks links={[data.parent]} onOpen={onOpen} />
                  </section>
                )}
                {data.description && (
                  <section aria-label="Description" className="flex flex-col gap-1">
                    <h3 className="text-body-sm-medium text-primary">Description</h3>
                    <p className="text-body-sm-regular whitespace-pre-line text-secondary">{data.description}</p>
                  </section>
                )}
                {data.tasks.length > 0 && (
                  <section aria-label="Its tasks" className="flex flex-col gap-1">
                    <h3 className="text-body-sm-medium text-primary">Tasks</h3>
                    <TaskLinks links={data.tasks} onOpen={onOpen} />
                  </section>
                )}
                <section aria-label="Comments" className="flex flex-col gap-2">
                  <h3 className="text-body-sm-medium text-primary">Comments</h3>
                  {data.comments.length === 0 && <p className="text-body-sm-regular text-tertiary">No comments yet.</p>}
                  <ul className="flex flex-col gap-2">
                    {data.comments.map((c) => (
                      <li key={c.id} className="rounded-md border border-subtle px-3 py-2">
                        <p className="text-caption-md-regular text-tertiary">
                          {c.actor_name}, {day(c.at)}
                        </p>
                        <p className="text-body-sm-regular whitespace-pre-line text-primary">{c.text}</p>
                      </li>
                    ))}
                  </ul>
                  <form
                    className="flex flex-col gap-2"
                    onSubmit={(event) => {
                      event.preventDefault();
                      void act(
                        "comment",
                        () => tasksService.comment(workspaceSlug, task.id, comment),
                        "Comment added.",
                        "Comment not added"
                      ).then(() => setComment(""));
                    }}
                  >
                    <TextAreaField
                      size="lg"
                      name="comment"
                      label="Add a comment"
                      description="Mentions, attachments and the whole history are on the task's page in Plane."
                      rows={2}
                      value={comment}
                      onChange={(event) => setComment(event.target.value)}
                    />
                    <div>
                      <Button
                        variant="secondary"
                        size="sm"
                        stretch="auto"
                        type="submit"
                        loading={busy === "comment"}
                        label="Add comment"
                      />
                    </div>
                  </form>
                </section>
              </div>
            )}
          </DialogBody>
        </DialogMain>
        <DialogActions>
          {data && task && (
            <div className="flex flex-1 flex-wrap items-center gap-2">
              {data.can_take && (
                <Button
                  variant="primary"
                  size="md"
                  stretch="auto"
                  label="Take it"
                  loading={busy === "take"}
                  onClick={() =>
                    void act(
                      "take",
                      () => tasksService.act(workspaceSlug, task.id, "take"),
                      `You own ${task.key}.`,
                      "Not taken"
                    )
                  }
                />
              )}
              {mayHand && (
                <Button
                  variant="secondary"
                  size="md"
                  stretch="auto"
                  label={task.owner_user_id ? "Hand over" : "Assign"}
                  onClick={() => setDialog("hand")}
                />
              )}
              {mayQueue && task.open && !task.archived && (
                <Button
                  variant="secondary"
                  size="md"
                  stretch="auto"
                  label="Back to the queue"
                  onClick={() => setDialog("queue")}
                />
              )}
              {data.can_edit && !task.archived && (
                <Button
                  variant="secondary"
                  size="md"
                  stretch="auto"
                  label="Change"
                  onClick={() => setDialog("change")}
                />
              )}
              {task.moved && data.can_run_queue && (
                <Button
                  variant="secondary"
                  size="md"
                  stretch="auto"
                  label="Release"
                  loading={busy === "release"}
                  onClick={() =>
                    void act(
                      "release",
                      () => tasksService.act(workspaceSlug, task.id, "release"),
                      `Released ${task.key} to its owner's department.`,
                      "Not released"
                    )
                  }
                />
              )}
              {task.archived && data.can_edit && (
                <Button
                  variant="secondary"
                  size="md"
                  stretch="auto"
                  label="Restore"
                  loading={busy === "restore"}
                  onClick={() =>
                    void act(
                      "restore",
                      () => tasksService.act(workspaceSlug, task.id, "restore"),
                      `Restored ${task.key} from the archive.`,
                      "Not restored"
                    )
                  }
                />
              )}
              <Link href={data.plane_url} className="text-body-sm-medium text-accent-primary hover:underline">
                Open in Plane
              </Link>
            </div>
          )}
          <Button variant="secondary" size="md" stretch="auto" label="Close" onClick={onClose} />
        </DialogActions>
      </DialogContent>
      {data && (
        <>
          <ChangeTaskDialog
            open={dialog === "change"}
            workspaceSlug={workspaceSlug}
            meta={meta}
            detail={data}
            onClose={() => setDialog(null)}
            onSaved={saved}
          />
          <HandOverDialog
            open={dialog === "hand" || dialog === "queue"}
            toQueue={dialog === "queue"}
            workspaceSlug={workspaceSlug}
            meta={meta}
            detail={data}
            onClose={() => setDialog(null)}
            onSaved={saved}
          />
        </>
      )}
    </Dialog>
  );
}
