/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { MetaFunction } from "react-router";
import { PageWrapper } from "@/components/common/page-wrapper";
import { InvitePerson } from "@/teamos/components/invite-person";

/** /god-mode/people/: invite someone to a workspace and place them in its org chart, in one step. */
export default function TeamosPeoplePage() {
  return (
    <PageWrapper
      header={{
        title: "People",
        description:
          "Invite someone to a workspace and place them in its org chart in one step: their name, department, role and who they report to. They get Plane's invitation email, and their login is linked to their place when they sign up.",
      }}
    >
      <InvitePerson />
    </PageWrapper>
  );
}

export const meta: MetaFunction = () => [{ title: "People - God Mode" }];
