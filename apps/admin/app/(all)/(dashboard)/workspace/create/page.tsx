/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { observer } from "mobx-react";
// components
import { PageWrapper } from "@/components/common/page-wrapper";
// types
import type { Route } from "./+types/page";
// local
import { WorkspaceCreateForm } from "./form";
import { TeamosWorkspaceLimitGate } from "@/teamos/workspace-limit"; // TEAMOS: the workspace limit

const WorkspaceCreatePage = observer(function WorkspaceCreatePage(_props: Route.ComponentProps) {
  return (
    <PageWrapper
      header={{
        title: "Create a new workspace on this instance.",
        description: "You will need to invite users from Workspace Settings after you create this workspace.",
      }}
    >
      {/* TEAMOS: begin (at the workspace limit the page says why instead of showing the form) */}
      <TeamosWorkspaceLimitGate>
        <WorkspaceCreateForm />
      </TeamosWorkspaceLimitGate>
      {/* TEAMOS: end */}
    </PageWrapper>
  );
});

export const meta: Route.MetaFunction = () => [{ title: "Create Workspace - God Mode" }];

export default WorkspaceCreatePage;
