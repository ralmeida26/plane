# The TeamOS pages

The TeamOS pages are pages of Plane's own web app: `apps/web/teamos/`. They are built into Plane's web image and use Plane's sign-in, workspace, sidebar, header and components, so they add no service and no second app. They replace test-plane's static pages and their shared helper (`plane-app/static/lib.js`, `lib.css`): Plane already does what that helper did (the sign-in gate, choosing the workspace, the navigation, dialogs). The settings for the whole installation are in God mode instead ([admin.md](admin.md)).

## How they join Plane

Marked lines in Plane's files:

| `apps/web/app/(all)/workspace-invitations/page.tsx`                      | The import of `invitationReason` and `showInvitationRefusal`; the page an invitation link opens says why it does not open, in a block, and a refused Accept or Ignore shows the reason instead of logging it ([Sign-in and invitations](#sign-in-and-invitations))                                                                                                                                                                            |
| `apps/web/app/(all)/invitations/page.tsx`                                | The import of `reasonOr`; a refused "Join" of the person's own invitations shows the server's reason instead of "Something went wrong" ([Sign-in and invitations](#sign-in-and-invitations))                                                                                                                                                                                                                                                  |
| ------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `apps/web/app/routes/extended.ts`                                  | `import { teamosRoutes } from "../../teamos/routes";`, and `extendedRoutes` is `[...teamosRoutes]` instead of Plane's empty list ([Routes](#routes))                                                                                                                                                                                                |
| `apps/web/components/workspace/sidebar/sidebar-menu-items.tsx`     | `import { TeamosSidebarItems } from "@/teamos/components/sidebar-items";`, and `<TeamosSidebarItems />` after Plane's own items at the top of the menu ([In Plane's sidebar](#in-planes-sidebar))                                                                                                                                                   |
| `apps/web/store/root.store.ts`                                     | `import { TeamosRootStore } from "@/teamos/store/root.store";`, the field `teamos: TeamosRootStore;`, and `this.teamos = new TeamosRootStore();` in the constructor and in `resetOnSignOut()` ([Talking to our API](#talking-to-our-api))                                                                                                           |
| `apps/web/components/workspace/settings/member-columns.tsx`        | A block importing `@/teamos/components/members/instance-admin`; in `NameColumn` `teamosLocked`, `<TeamosInstanceAdminBadge />` after the name (a block) and `!teamosLocked` before the menu (Remove, Leave); in `AccountTypeColumn` `teamosLocked` makes the role plain text, as Plane shows a member's own ([Members settings](#members-settings)) |
| `apps/web/components/settings/project/sidebar/item-categories.tsx` | The import of `TeamosProjectSettingsItems` and `<TeamosProjectSettingsItems category={category} projectId={projectId} />` at the end of each category's list, which draws "Templates" in Work structure only ([Templates](#templates))                                                                                                              |
| `apps/web/components/workspace/settings/invitations-list-item.tsx` | Blocks: the import of `@/teamos/components/invitations/invitations`; `<TeamosInvitationExpiry />` before the "Pending" badge; `teamosResendInviteItem()` first in the row's menu; and `const resendInvite = useTeamosResendInvite();` ([Members settings](#members-settings))                                                                       |

## Routes

Plane ships `extended.ts` as an empty list for routes added to its own. `app/routes.ts` merges it with Plane's routes in `app/routes/core.ts`, which stays as Plane ships it. The merge (`mergeRoutes()` in `app/routes/helper.ts`) joins two routes that name the same file. So `teamos/routes.ts` names Plane's layouts, by the files Plane's own routes use for them, and puts ours inside:

```
./(all)/layout.tsx                          Plane: signed in
  ./(all)/[workspaceSlug]/layout.tsx        Plane: the workspace
    ./(all)/[workspaceSlug]/(projects)/layout.tsx   Plane: the sidebar
      ../teamos/app/layout.tsx              ours: the TeamOS header and the error view
        :workspaceSlug/teamos               ../teamos/app/page.tsx
        :workspaceSlug/teamos/chart         ../teamos/app/chart/page.tsx
        :workspaceSlug/teamos/people        ../teamos/app/people/page.tsx
        :workspaceSlug/teamos/people/:personId   ../teamos/app/people/profile.tsx
        :workspaceSlug/teamos/structure     ../teamos/app/structure/page.tsx
    ./(all)/[workspaceSlug]/(settings)/layout.tsx   Plane: the settings
      ./(all)/[workspaceSlug]/(settings)/settings/projects/layout.tsx              Plane: project settings
        ./(all)/[workspaceSlug]/(settings)/settings/projects/[projectId]/layout.tsx   Plane: one project's
          :workspaceSlug/settings/projects/:projectId/templates   ../teamos/app/templates/page.tsx
```

A TeamOS page therefore checks the sign-in and the workspace exactly as Plane's own workspace pages do (Stickies, Drafts, Notifications). If Plane renames or moves one of those three layout files, our pages stop being nested in it: the web app's type check and build still pass, so the end-to-end tests are what catch it.

## Files

| `apps/web/teamos/components/format.ts`                      | `GROUP_LABELS` and `PRIORITY_LABELS` (Plane's words for its state groups and priorities), `day()` and `plural()`                                                                                                                                                                                                                                |
| `apps/web/teamos/components/auth/reasons.ts`                | `reasonOr(error, plane)`, `invitationReason(error, plane)` and `showInvitationRefusal(error, title)`: the server's reason for Plane's sign-in, sign-up and invitation pages ([Sign-in and invitations](#sign-in-and-invitations))                                                                                                               |
| -------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --- |
| `apps/web/teamos/app/header.tsx`                         | The header: a breadcrumb "TeamOS" with Plane's building icon, built as Plane builds its workspace page headers, and the page's name after it on a page under the home (`PAGES`: "My chart", "People", "Org structure")                                                                                                                          |
| `apps/web/teamos/app/page.tsx`                           | `/:workspaceSlug/teamos`, the TeamOS home of a workspace: it says that the company pages appear there as they are added, and shows "Your access in this workspace"                                                                                                                                                                              |
| `apps/web/teamos/components/chart/`                      | `tree.tsx` (`TreeRoot`, `TreeBranch`, `TreeItem`: a tree as nested lists, with the lines that join them; My chart and Structure › Roles draw theirs with it), `chart-model.ts` (`ChartModel`: who reports to whom, `managersAbove`, `depthBelow`, `top`, `startsDepartment`) and `chart-tree.tsx` (`ChartTree`, the cards and department boxes) |
| `apps/web/teamos/components/people/`                     | `person-avatar.tsx` (`PersonAvatar`, the picture or initials; `PersonLine`; `StatusBadge`) and `person-dialog.tsx` (`PersonDialog`: add or change someone, with the review step)                                                                                                                                                                |
| `apps/web/teamos/components/structure/`                  | Its parts (`roles.tsx` with `role-lines.tsx`, the reporting lines; `levels.tsx`, `departments.tsx`, `permissions.tsx`, `logs.tsx`) and what they share (`common.tsx`: the dialog, the name dialog, the table, `useStructureChange`, the labels)                                                                                                 |
| `apps/web/teamos/components/invitations/invitations.tsx` | `TeamosInvitationExpiry`, `useTeamosInvitations()`, `expiryText()`, `useTeamosResendInvite()` and `teamosResendInviteItem()`, which Plane's invitation row uses ([Members settings](#members-settings))                                                                                                                                         |
| `apps/web/teamos/store/people.store.ts`                  | `TeamosPeopleStore`: each workspace's chart and people and each person's profile, or why they could not be read; `review()`, and `save()`, which keeps the profile the server answers with and reads the list again                                                                                                                             |

Our code imports Plane's with Plane's own alias, `@/` for `apps/web/`, so ours is `@/teamos/…`. Components come from Plane's packages (`@plane/blocks`, `@makeplane/propel`), so the pages look like Plane in light and dark.

## In Plane's sidebar

The TeamOS pages are items of Plane's own sidebar menu, after Plane's items at its top (Home, then whichever of Your work, Stickies and Drafts the person chose to show), above Plane's "Workspace" group, so Plane's pages and ours are one menu. test-plane added its "Org chart" and "Dashboard" items by copying Plane's Drafts item in the browser and putting the copies back whenever Plane redrew the menu, and opened every app from a 9-dot launcher in Plane's top bar (`plane-app/static/apps.js`); both are gone.

- **The items** are `TEAMOS_SIDEBAR_ITEMS` in `teamos/components/sidebar-items.tsx`, in the order they show. Each has a label, the page's address inside the workspace (`/teamos/`, written as Plane writes its own), Plane's workspace roles that see it, an icon from Plane's icon set, and whether it is the current page only on its own address (`exact`) or also on the pages under it. Today there are four, for every role: "TeamOS" (the home, current only on its own address), "My chart" (`/teamos/chart/`, with Plane's work graph icon), "People" (`/teamos/people/`, with Plane's members icon, also current on a profile) and "Org structure" (`/teamos/structure/`, with Plane's hierarchy icon).
- **They look and act like Plane's.** `TeamosSidebarItems` draws them with the list components Plane's own items use (`ListItem`, `ListItemLink`), marks the current page (`aria-current="page"`), and on a click closes the sidebar on a narrow screen and the "More" panel, as Plane's `SidebarItemBase` does. It does not use `SidebarItemBase` itself, which takes its labels from Plane's translations and its icons from a fixed list of Plane's keys.
- **The roles only hide the item.** Whether a person may use a page is decided by the page and our API ([backend.md](backend.md#permissions)), never by the sidebar.
- **They are always shown.** Plane lets each person hide or pin some of its items (its navigation preferences, and "More"); ours are not in those preferences yet.

## My chart

`/:workspaceSlug/teamos/chart` shows the org chart of today from where the reader is, from `GET …/chart/` ([backend.md](backend.md#people)). It replaces the My chart tab of test-plane's `static/org.html`.

- **The tree** is drawn top down as nested lists, with a line joining each person to their manager. It starts at the highest manager on screen and shows everyone under them down to the centred person, and so many levels below them. Each card has the picture, the name, the role, and the level and "N direct reports"; the centred one is marked (`aria-current`) and has a "Profile" link; the reader's own name says "(you)".
- **Departments.** Where a person's department is not their manager's, a box with the department's name (its path on hover) stands over them and the others of it under the same manager, its lead first.
- **Moving around.** A name centres the chart on that person, one level up and one down. "View up" shows one more manager above; "View down" one more level below; each is off when there is nothing more to show. "Centre on me" returns to the reader. `?focus=<person id>&up=<n>&down=<n>` is the view, so each has its own address and Back goes to the previous one.
- **Outside the chart.** Someone who is not in it today reads "You are not in the org chart, so it is shown from the top. Whoever keeps the chart can add you." and the chart opens at its top (of those who report to nobody, the one on the highest level). An address of someone not in the chart today says "The person in this address is not in the org chart today." With nobody in the chart: "Nobody is in the org chart yet.", and for an editor a link to People.

## People

`/:workspaceSlug/teamos/people` lists everyone in the company's org chart, from `GET …/people/` ([backend.md](backend.md#people)): their picture and name (a link to their profile), role, department, manager (a link) and start date, with "Find a person" to narrow it by name, role or department. Someone due to start shows "Starts" and the day, someone who has left "Left" and the day; only the instance admin, who alone edits the chart, sees them. Someone with an end date shows "Leaves" and the day. For an editor, "Planned changes" lists the role changes waiting for their day, each with "Cancel"; "Parked logins" lists the members outside the chart, and "Invited, not joined yet" the invitations nobody in the chart has, each with "Add to the chart", which opens the add dialog with them chosen. Someone outside the chart reads "You are not in the org chart: you have no role, manager or team here. Whoever keeps the chart can add you." It replaces the people parts of test-plane's `static/org.html`.

- **Add a person** (only for the instance admin, who alone edits the org chart) opens `PersonDialog`: "Who to add" (the parked logins, as "Name (email)", and the invitations, as "email · invited DATE"; with neither, it says to invite someone in Plane's workspace settings first), "Name in the chart" (their name in Plane, to change if need be), "Role", "Reports to" ("As the role map: …", or a role on a higher level for an exception) and "Start date".
- **The review step.** "Review" asks the server (`?review=1`) and shows where they land: role, level, department path, the role they report to, their manager, when they join, their email and login ("…, linked now", or "Linked when they join the workspace"), and the server's notes. "Back" returns to the form; "Add the person" saves and opens their profile. A refusal shows the server's reason in the dialog.
- **A profile** (`/:workspaceSlug/teamos/people/:personId`) shows the picture, name and role, and "In the chart": role, level, department path, reports to, manager (a link), start date, the email (for an editor, and on one's own profile) and the Plane account (the login's name, "Linked when … joins the workspace", "No longer a member of the workspace" or "None"). Under it, "Reports to them" and "Also in" their department. "Change" (for an editor) opens the same dialog and review, with "Email" and "Login" ("No login", their login, or a parked one; the hint says when a login taken off is not linked again by email), and two more fields: "Effective date", once the role or reporting role changes (a later day keeps it as a planned change), and "Leaves on", the first day they are no longer in the chart (empty it to withdraw a date still to come, or to bring back someone who has left). The review then shows "Takes effect" ("Now", or the day "as a planned change") and "Leaves on"; a rename alone says "Their place in the chart stays as it is." A planned change shows above the facts ("Planned: moves to …"), with "Cancel the planned change" for an editor. "History" lists the person's changes, newest first, with "(planned)" or "(cancelled)" and who made each; the person, whoever is above them and editors see it.
- **The picture** is Plane's own avatar component with the person's Plane profile picture (`getFileURL`), or their initials.
- **The header** reads TeamOS › People › the person's name on a profile.

## Org structure

`/:workspaceSlug/teamos/structure` shows the company's roles, and for the instance admin, who alone edits the org chart, its levels, departments, permissions and the log of changes, from `GET …/structure/` ([backend.md](backend.md#structure)). It replaces the Structure tab of test-plane's `static/org.html` (its Roles, Levels, Departments & roles, Permissions and Logs parts).

- **Who has which parts (the chart edit rights).** The instance admin (`can_edit`, [backend.md](backend.md#permissions)) has the parts as Plane's tabs: Roles (first), Levels, Departments, Permissions and Logs; `?part=levels|departments|permissions|logs` opens one, so a tab has its own address, and an editor with no levels and no roles yet starts on Levels. Everyone else has the Roles part alone, with no tabs and no buttons, and is told why, in our API's words (`edit_refusal`), "You may not edit the org chart: only the instance admin changes its levels, departments, roles and people."; a `?part=` of another part opens Roles. The server refuses their changes anyway, and the log to them ([backend.md](backend.md#audit-trail)).
- **Roles as reporting lines** ("Reporting lines", the first view): each role a box under the role it reports to, top first, then by level and name, with its department and level, who holds it (links to their profiles), its acting holder and a "Lead role" badge; a dashed box is a vacant role. "List" shows the table below, where an editor adds, edits and retires roles; `?view=list` is that view, kept when the tab changes.
- **Levels:** the ladder top first, each with its number of roles; Add a level, Type the ladder (one line, top first), Move up, Move down, Rename and Retire.
- **Departments:** each with its path (from the lead role's reporting line), lead role (a select), who leads it today, and its numbers of roles and people; Add a department, Rename, Merge into…, Split… and Retire.
- **Roles:** each with its department, level, the role it reports to, who holds it (or Vacant), its acting holder, and a "Lead role" badge; Add a role and Edit open one dialog, which offers only roles on a higher level to report to; Retire.
- **Permissions:** one row per level, and under it one row per role on it; one column per setting. A level's select offers Automatic, a role's offers As its level, besides Yes and No (or the scopes). Under a role's select, what a holder may do and where it comes from ("No · role", "Yes · automatic"). With "Own and named departments", Departments… chooses the named ones.
- **Logs** (editors only): "The changes to the org chart, newest first", from `GET …/audit/?area=chart&limit=20` ([backend.md](backend.md#audit-trail)): When, Who (the name Plane showed for them then, or "System"), Change (the summary). "Show 20 older changes" reads the next page (`next_before`). It is read again each time the tab opens.
- **The company's word for a level.** The page calls a level what the company does, from `terms` in `GET …/structure/` (the setting `level_term`, [backend.md](backend.md#settings)): the Levels tab and heading, "Add a band", "Band name", the Level column of Roles and Permissions, "As its band", the role dialog, and their hints. `levelWords()` in `components/structure/common.tsx` makes the forms (Band, Bands, band, bands, A band, a band; "an" before a vowel; a word in capitals such as "JG" stays as it is). "Level" when the company set none.
- **The real reason.** A refused change shows the server's reason: in the dialog, which stays open, or in a toast for a button or a select (`useStructureChange`). After a change the page draws the structure the server answers with.

## Members settings

Plane's own page (`/:workspaceSlug/settings/members`), where an admin of the workspace changes members' roles, removes them and sees its pending invitations, and a member leaves.

- **The instance admin's row** says "Instance admin" after their name (its tooltip: "The instance admin's role in the workspace cannot be changed, and they cannot be removed from it or leave it."), shows their role as plain text and has no menu, so neither Remove nor Leave, since the server refuses all three ([backend.md](backend.md#the-instance-admins-place)). Who is one comes from `GET …/instance-admins/`, read once for the page (`TEAMOS_INSTANCE_ADMINS_<slug>`); when it cannot be read the row stays as Plane has it, and the server still refuses with the reason.

An invitation is valid for 7 days ([backend.md](backend.md#invitations)):

- **When it expires.** Before each pending invitation's "Pending" badge: "Expires in 6 days", "Expires in 5 hours" under a day, or "Expired" in red, from `GET …/invitations/`, read once for the page (`TEAMOS_INVITATIONS_<slug>`) and again when a row shows an invitation the list does not have yet. Its tooltip says when it was sent and until when it is valid, or that it can no longer be accepted, is removed shortly and that Resend invite sends a new one.
- **Resend invite**, first in the row's menu (with Copy link and Remove): a new invitation to the same address, valid for 7 days again. A toast says "A new invitation was sent to nina@example.com, valid for 7 days. The link in the earlier email no longer works.", or "Invitation not sent again" with the server's reason. Then Plane's list and ours are read again, since the earlier invitation is gone.

## Templates

"Templates" in Plane's project settings, under Work structure after Labels (`/:workspaceSlug/settings/projects/:projectId/templates`), lists the project's work item templates ([backend.md](backend.md#work-item-templates)): each with its name, a "Default" badge, what it is for, its fields ("Workshop name (required)"), what it sets ("State Todo · Priority High · Labels Urgent · Assignee: the Handler") and when and by whom it was last changed. Every member of the project sees it; an admin of the project or of the workspace also has "Add a template", Edit and Remove.

- **The editor** (one dialog, "New template" or `Edit "Workshop survey"`): Name, What it is for (shown in the create form), Default for this project; the fields the work item asks for, each a name, a type (Text, Number, Date, Choice), options for a choice ("Motor, Property"), Required, Up, Down and Remove, with "Add a field" and "Use a field of this workspace"; Title (a field in braces, such as `{Workshop name}`); Description; State and Priority ("Not set by the template" or one of the project's); Labels; Assignee: "Not set by the template", "These people" (the project's members who can be assigned) or "Whoever holds a role of the org chart" (it says who holds it today); and "An assignee is required". A refusal stays in the dialog with the server's reason. "Added "…"", "Saved "…"" and the removal's message come as toasts.
- **The description** is typed as lines: one per paragraph, `- ` before a bullet and `# ` before a heading, saved as Plane's editor's HTML (`textToDescription()`), and read back the same way (`descriptionToText()`). Other formatting is not kept when a template is edited here.
- **Not here yet.** Plane's rich text editor for the description; picking a template in Plane's create form comes with the next row.

## Talking to our API

Our pages reach `/api/teamos/` ([backend.md](backend.md)) the way Plane's pages reach Plane's API, through a service, a store and a hook:

- **Services** (`teamos/services/`) extend `TeamosAPIService`, which is Plane's own `APIService`: the same address (`API_BASE_URL`), the session cookie, and Plane's sign-in redirect when the server answers 401. One service per area of our API; each method is one endpoint. A service reads with `read()` and changes with `send()` (POST, PATCH or DELETE with a JSON body).
- **Every failure is a `TeamosApiError`** whose message is the real reason, ready to show: our API's `error` as it wrote it (with its `code`, and `fields` or `rule` when there are any), "TeamOS could not be reached: …" when no answer came, or "The server answered 502 Bad Gateway, without a reason." when an answer had no reason in our error shape. A page shows the message as it is, never "something went wrong".
- **Stores** (`teamos/store/`) are MobX stores, as Plane's are. They live in `TeamosRootStore`, which is the field `teamos` of Plane's root store (four marked lines in `store/root.store.ts`), so Plane makes them when it starts and makes them again on sign-out: nothing one person read stays for the next.
- **Hooks** (`teamos/hooks/use-teamos.ts`) hand a page a store, as Plane's `useAppTheme()` and the like do. A page reads with SWR, as Plane's do: `useSWR(key, () => store.fetch…(…))`.

The first store is the person's access: `useTeamosAccess()` reads `GET /api/teamos/workspaces/<slug>/me/` into `TeamosAccessStore`, by workspace. `can(workspaceSlug, "can_edit_chart")` ("Manage the company set-up", or any other permission) is false until the access is read, so a page offers a button only once our API says the person may use it; the API checks again on every request. If the access cannot be read, `getError(workspaceSlug)` says why.

The second is the structure: `useTeamosStructure()` reads `GET …/structure/` into `TeamosStructureStore`. Its `change()` sends a change and keeps the structure the server answers with; a refusal is thrown as a `TeamosApiError` for the page to show, and the structure stays as it was.

The third is the people: `useTeamosPeople()` reads `GET …/people/` and each profile into `TeamosPeopleStore`; `review()` asks for the review step, and `save()` adds or changes someone, keeps the profile the server answers with and reads the list again. `fetchChart()` reads My chart's `GET …/chart/` (its error is kept under `chart:<slug>`).

The fourth is the audit trail: `useTeamosAudit()` reads the chart's changes (`GET …/audit/?area=chart`) into `TeamosAuditStore`, `CHART_LOG_PAGE` (20) at a time; `fetchChartLog(slug, true)` adds the page below those already read.

The TeamOS home shows it under "Your access in this workspace": the Plane role; the person's name, role and department in the org chart, or "Not in this workspace's org chart"; each permission with a tick or a cross and where it comes from ("from your role", "from your level", "from your place in the chart", "as a workspace admin", "as someone not in the org chart"); whose work they see; and whom they may assign work to. If it cannot be read, it says "Your access could not be read:" and the reason.

## Sign-in and invitations

Plane's sign-in (`/`) and sign-up (`/sign-up`) pages, the page an invitation's link opens (`/workspace-invitations/`) and the person's own invitations (`/invitations`) map a refusal to fixed words by its code. The backend says why ([backend.md](backend.md#sign-up-and-sign-in), [Invitations](backend.md#invitations)), and marked lines show it (`teamos/components/auth/reasons.ts`):

- **The email step**, on either page, stays on the email and its banner gives the reason, `stranger@example.com has not been invited. New accounts are created by invitation only: ask an admin of the workspace to invite this address, then sign up with it.` (or the invitation's expiry, an account in no workspace, a removed member), where Plane says "Sign up disabled. Please contact your administrator." A refused code request says its reason the same way. Plane's own refusals (an invalid address, too many requests) keep Plane's words: they carry no `error`.
- **An invitation link that does not open** still says "This invitation link is not active anymore.", and under it why: its expiry ("This invitation expired on 13 December 2026. Invitations are valid for 7 days: ask an admin of the workspace to send it again."), or, when Plane no longer has it (`404`), "This invitation no longer exists: it was withdrawn, or sent again with a new link. Use the link in the latest email you were sent, or ask an admin of the workspace to invite you again." A refused Accept or Ignore shows a toast, "Not joined" or "Not ignored", with the reason; Plane only logged it.
- **Joining one's own invitations** that include an expired one shows the server's reason ("An invitation you selected expired. …") instead of "Something went wrong. Please try again."

## When a page fails

A TeamOS page that fails shows "This page could not be shown" and the real reason, inside Plane's sidebar and header, with a Reload button. The reason is what the server said (the `error` of our API's error shape, after the status), or the error's own message. Plane's own error page takes the whole window and says only that something went wrong; ours never does.

## URLs

Every TeamOS page is under `/:workspaceSlug/teamos`, so none can take an address Plane uses now or later. Each feature adds its page there (`/:workspaceSlug/teamos/org-chart`, for example) by adding a route inside our layout in `teamos/routes.ts`, and its item to `TEAMOS_SIDEBAR_ITEMS`.

## Checks

The same as Plane's web app, run from the top of the repository with Plane's pnpm version:

```bash
pnpm turbo run check:types --filter=web
pnpm --filter web exec oxlint teamos app/routes/extended.ts components/workspace/sidebar/sidebar-menu-items.tsx
pnpm --filter web exec oxfmt --check teamos app/routes/extended.ts components/workspace/sidebar/sidebar-menu-items.tsx
pnpm turbo run build --filter=web
```

CI runs the type check on every pull request (`.github/workflows/teamos-ci.yml`, "types"), and builds the web image.
