# TeamOS in God mode

God mode is Plane's instance admin app (`apps/admin/`, served at `/god-mode/`), where the instance admin sets up the whole installation: its name, mail, sign-in, workspaces. The settings of TeamOS that belong to the whole installation, rather than to one workspace, go there too: `apps/admin/teamos/`. They are built into Plane's God mode image and use its sign-in check, sidebar, header and components, so they add no service and no second app.

test-plane changed God mode from the outside: a script added to God mode's `index.html` (`plane-app/static/god.js`) took the "Create workspace" buttons away once the workspace limit was reached and replaced the instance setup form until the invitation link was opened. Those features come back as features of their own, as settings and checks here and in Plane's own views; the script does not. The workspace limit is back ([Workspaces](#workspaces)).

## How it joins God mode

Marked lines in Plane's files:

| Plane file                                                   | Lines                                                                                                                                                                                                                                                                                                                                                                         |
| ------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `apps/admin/app/routes.ts`                                   | `import { teamosAdminRoutes } from "../teamos/routes";`, and `...teamosAdminRoutes,` after God mode's own pages inside its dashboard layout                                                                                                                                                                                                                                   |
| `apps/admin/hooks/use-sidebar-menu/index.ts`                 | `import { TEAMOS_SIDEBAR_MENU_LINKS } from "@/teamos/menu";`, and `...TEAMOS_SIDEBAR_MENU_LINKS,` after God mode's own entries                                                                                                                                                                                                                                                |
| `apps/admin/components/common/header/extended.ts`            | `import { TEAMOS_HEADER_SEGMENT_LABELS } from "@/teamos/menu";`, and `EXTENDED_HEADER_SEGMENT_LABELS` is `{ ...TEAMOS_HEADER_SEGMENT_LABELS }` instead of Plane's empty object                                                                                                                                                                                                |
| `apps/admin/app/(all)/(dashboard)/workspace/page.tsx`        | `useTeamosWorkspaceLimit()`; "Create workspace" only while there is room, in a `TEAMOS: begin` / `end` block; `<TeamosWorkspaceLimitNote />` under it ([Workspaces](#workspaces))                                                                                                                                                                                             |
| `apps/admin/app/(all)/(dashboard)/workspace/create/page.tsx` | The form inside `<TeamosWorkspaceLimitGate>`, in a block ([Workspaces](#workspaces))                                                                                                                                                                                                                                                                                          |
| `apps/admin/app/(all)/(dashboard)/workspace/create/form.tsx` | A refused create says "Workspace could not be created: " and the server's reason (`reasonOf`) instead of "Please try again.", in a block. Here and in `workspace/page.tsx`, a marked `oxlint-disable-next-line promise/always-return` above a `.then` of Plane's own: the commit hook lints every staged file whole, with warnings as errors, and these lines of Plane's warn |

God mode has no list of added routes, as the web app has (`extended.ts`), so the route goes into `app/routes.ts` itself, as one marked line. Its header names each page from the segments of the address, from Plane's labels and the extended ones (`extended.ts`, which Plane ships empty); without ours the page would be called "TEAMOS".

## Routes

```
./(all)/(dashboard)/layout.tsx    God mode: signed in as the instance admin, its sidebar and header
  ../teamos/app/layout.tsx        ours: the error view
    teamos                        ../teamos/app/page.tsx
```

A TeamOS page therefore checks the instance admin's sign-in exactly as God mode's own settings pages do (General, Email, Workspaces). Route files are named from God mode's `app/` folder, where React Router reads them, so ours start with `../teamos/`.

## Files

| File                                                       | What it is                                                                                                                                                                                                                                                        |
| ---------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `apps/admin/teamos/routes.ts`                              | `teamosAdminRoutes`, our pages, inside God mode's dashboard layout                                                                                                                                                                                                |
| `apps/admin/teamos/menu.ts`                                | `TEAMOS_SIDEBAR_MENU_LINKS`, our entries in God mode's menu, and `TEAMOS_HEADER_SEGMENT_LABELS`, what its header calls our pages                                                                                                                                  |
| `apps/admin/teamos/app/layout.tsx`                         | The layout of every TeamOS page in God mode. Its `ErrorBoundary` shows the error view                                                                                                                                                                             |
| `apps/admin/teamos/app/page.tsx`                           | `/god-mode/teamos/`, "TeamOS": "Settings of TeamOS for this installation.", with each feature's settings: Workspaces. Its tab title is "TeamOS Settings - God Mode"                                                                                               |
| `apps/admin/teamos/components/workspace-limit-setting.tsx` | `WorkspaceLimitSetting`, the Workspaces section of that page ([Workspaces](#workspaces))                                                                                                                                                                          |
| `apps/admin/teamos/workspace-limit.tsx`                    | `readInstanceSettings()` and `saveInstanceSettings()` (`GET`, `PATCH /api/teamos/instances/settings/`, with God mode's session), `useTeamosWorkspaceLimit()`, `TeamosWorkspaceLimitNote` and `TeamosWorkspaceLimitGate`, which God mode's own workspace pages use |
| `apps/admin/teamos/components/page-error.tsx`              | The error view, and `reasonOf(error)`, as in the web app ([web.md](web.md#when-a-page-fails))                                                                                                                                                                     |

Our code imports God mode's with God mode's own alias, `@/` for `apps/admin/`, so ours is `@/teamos/…`. Pages use God mode's `PageWrapper` (a title, a description and the page), so they look like its own settings pages.

## In God mode's menu

"TeamOS" is the last entry of God mode's menu, after "Images in Plane", with Plane's building icon; its tooltip says "Settings of TeamOS for this installation.". It is drawn by God mode's own menu, so it looks and acts like the others: marked as the current page on `/god-mode/teamos/` and below, an icon only when the menu is folded, and the menu closes after a click on a narrow screen. Each feature with God mode settings adds them to this page, or a page and an entry of its own to `TEAMOS_SIDEBAR_MENU_LINKS`.

## Workspaces

Workspaces are created in God mode only, and an installation holds one unless the instance admin allows more ([backend.md](backend.md#workspaces), [ADR 0007](adr/0007-workspaces-in-god-mode-only.md)).

- **God mode › TeamOS › Workspaces**: "Most workspaces in this installation", with "0 for no limit. This installation has N workspaces." and, at the limit, why no more can be created. "Save" sends it; a refusal shows "The limit was not saved: " and the server's reason, and a saved limit says "The workspace limit is saved." The section also points to Plane's own setting on God mode's Workspaces page, "Prevent anyone else from creating a workspace", which a TeamOS installation turns on the first time it starts.
- **God mode › Workspaces** has no "Create workspace" once the installation holds as many workspaces as it may, and says why ("This installation is limited to one workspace and it already exists. Another workspace cannot be created. To work in an existing one, ask the instance admin for an invitation."), with a link to change the limit. Its create page (`/god-mode/workspace/create`) shows that instead of the form, and a refused create shows the server's reason in its toast.

## When a page fails

A TeamOS page in God mode that fails shows "This page could not be shown" and the real reason, inside God mode's sidebar and header, with a Reload button, as in the web app. God mode's own error page says only "Something went wrong."; ours never does.

## Checks

The same as God mode's, run from the top of the repository with Plane's pnpm version:

```bash
pnpm turbo run check:types --filter=admin
pnpm exec oxlint apps/admin/teamos apps/admin/app/routes.ts apps/admin/hooks/use-sidebar-menu/index.ts apps/admin/components/common/header/extended.ts "apps/admin/app/(all)/(dashboard)/workspace"
pnpm exec oxfmt --check apps/admin/teamos apps/admin/app/routes.ts apps/admin/hooks/use-sidebar-menu/index.ts apps/admin/components/common/header/extended.ts "apps/admin/app/(all)/(dashboard)/workspace"
pnpm turbo run build --filter=admin
```

CI runs the type check on every pull request (`.github/workflows/teamos-ci.yml`, "types"), and builds the God mode image.
