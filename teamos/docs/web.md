# The TeamOS pages

The TeamOS pages are pages of Plane's own web app: `apps/web/teamos/`. They are built into Plane's web image and use Plane's sign-in, workspace, sidebar, header and components, so they add no service and no second app. They replace test-plane's static pages and their shared helper (`plane-app/static/lib.js`, `lib.css`): Plane already does what that helper did (the sign-in gate, choosing the workspace, the navigation, dialogs). The settings for the whole installation are in God mode instead ([admin.md](admin.md)).

## How they join Plane

Eight marked lines in three Plane files:

| Plane file                                                     | Lines                                                                                                                                                                                                                                     |
| -------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `apps/web/app/routes/extended.ts`                              | `import { teamosRoutes } from "../../teamos/routes";`, and `extendedRoutes` is `[...teamosRoutes]` instead of Plane's empty list ([Routes](#routes))                                                                                      |
| `apps/web/components/workspace/sidebar/sidebar-menu-items.tsx` | `import { TeamosSidebarItems } from "@/teamos/components/sidebar-items";`, and `<TeamosSidebarItems />` after Plane's own items at the top of the menu ([In Plane's sidebar](#in-planes-sidebar))                                         |
| `apps/web/store/root.store.ts`                                 | `import { TeamosRootStore } from "@/teamos/store/root.store";`, the field `teamos: TeamosRootStore;`, and `this.teamos = new TeamosRootStore();` in the constructor and in `resetOnSignOut()` ([Talking to our API](#talking-to-our-api)) |

## Routes

Plane ships `extended.ts` as an empty list for routes added to its own. `app/routes.ts` merges it with Plane's routes in `app/routes/core.ts`, which stays as Plane ships it. The merge (`mergeRoutes()` in `app/routes/helper.ts`) joins two routes that name the same file. So `teamos/routes.ts` names Plane's layouts, by the files Plane's own routes use for them, and puts ours inside:

```
./(all)/layout.tsx                          Plane: signed in
  ./(all)/[workspaceSlug]/layout.tsx        Plane: the workspace
    ./(all)/[workspaceSlug]/(projects)/layout.tsx   Plane: the sidebar
      ../teamos/app/layout.tsx              ours: the TeamOS header and the error view
        :workspaceSlug/teamos               ../teamos/app/page.tsx
```

A TeamOS page therefore checks the sign-in and the workspace exactly as Plane's own workspace pages do (Stickies, Drafts, Notifications). If Plane renames or moves one of those three layout files, our pages stop being nested in it: the web app's type check and build still pass, so the end-to-end tests are what catch it.

## Files

| File                                           | What it is                                                                                                                                                         |
| ---------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `apps/web/teamos/routes.ts`                    | Our routes, nested in Plane's layouts. Route files are named from Plane's `app/` folder, where React Router reads them, so ours start with `../teamos/`            |
| `apps/web/teamos/app/layout.tsx`               | The layout of every TeamOS page: Plane's `AppHeader` with our header, and Plane's `ContentWrapper` around the page. Its `ErrorBoundary` shows the error view       |
| `apps/web/teamos/app/header.tsx`               | The header: a breadcrumb "TeamOS" with Plane's building icon, built as Plane builds its workspace page headers                                                     |
| `apps/web/teamos/app/page.tsx`                 | `/:workspaceSlug/teamos`, the TeamOS home of a workspace: it says that the company pages appear there as they are added, and shows "Your access in this workspace" |
| `apps/web/teamos/components/page-error.tsx`    | The error view, and `reasonOf(error)`, which turns an error into words                                                                                             |
| `apps/web/teamos/components/sidebar-items.tsx` | `TEAMOS_SIDEBAR_ITEMS`, the TeamOS pages in Plane's sidebar, and `TeamosSidebarItems`, which draws them                                                            |
| `apps/web/teamos/components/my-access.tsx`     | `MyAccess`: what the signed-in person may do in the workspace, from `GET …/me/`                                                                                    |
| `apps/web/teamos/types.ts`                     | The shapes of our API's answers (`TTeamosAccess`, …) and of its refusals (`TTeamosErrorBody`)                                                                      |
| `apps/web/teamos/services/api.service.ts`      | `TeamosAPIService`, the base of our services, and `TeamosApiError`                                                                                                 |
| `apps/web/teamos/services/access.service.ts`   | `TeamosAccessService.getMyAccess(workspaceSlug)`                                                                                                                   |
| `apps/web/teamos/store/access.store.ts`        | `TeamosAccessStore`: each workspace's access, or why it could not be read, and `can(workspaceSlug, permission)`                                                    |
| `apps/web/teamos/store/root.store.ts`          | `TeamosRootStore`, our stores, held in Plane's root store                                                                                                          |
| `apps/web/teamos/hooks/use-teamos.ts`          | `useTeamosAccess()`, our stores' hooks, read from Plane's store context                                                                                            |

Our code imports Plane's with Plane's own alias, `@/` for `apps/web/`, so ours is `@/teamos/…`. Components come from Plane's packages (`@plane/blocks`, `@makeplane/propel`), so the pages look like Plane in light and dark.

## In Plane's sidebar

The TeamOS pages are items of Plane's own sidebar menu, after Plane's items at its top (Home, then whichever of Your work, Stickies and Drafts the person chose to show), above Plane's "Workspace" group, so Plane's pages and ours are one menu. test-plane added its "Org chart" and "Dashboard" items by copying Plane's Drafts item in the browser and putting the copies back whenever Plane redrew the menu, and opened every app from a 9-dot launcher in Plane's top bar (`plane-app/static/apps.js`); both are gone.

- **The items** are `TEAMOS_SIDEBAR_ITEMS` in `teamos/components/sidebar-items.tsx`, in the order they show. Each has a label, the page's address inside the workspace (`/teamos/`, written as Plane writes its own), Plane's workspace roles that see it, an icon from Plane's icon set, and whether it is the current page only on its own address (`exact`) or also on the pages under it. Today there is one: "TeamOS", for every role.
- **They look and act like Plane's.** `TeamosSidebarItems` draws them with the list components Plane's own items use (`ListItem`, `ListItemLink`), marks the current page (`aria-current="page"`), and on a click closes the sidebar on a narrow screen and the "More" panel, as Plane's `SidebarItemBase` does. It does not use `SidebarItemBase` itself, which takes its labels from Plane's translations and its icons from a fixed list of Plane's keys.
- **The roles only hide the item.** Whether a person may use a page is decided by the page and our API ([backend.md](backend.md#permissions)), never by the sidebar.
- **They are always shown.** Plane lets each person hide or pin some of its items (its navigation preferences, and "More"); ours are not in those preferences yet.

## Talking to our API

Our pages reach `/api/teamos/` ([backend.md](backend.md)) the way Plane's pages reach Plane's API, through a service, a store and a hook:

- **Services** (`teamos/services/`) extend `TeamosAPIService`, which is Plane's own `APIService`: the same address (`API_BASE_URL`), the session cookie, and Plane's sign-in redirect when the server answers 401. One service per area of our API; each method is one endpoint.
- **Every failure is a `TeamosApiError`** whose message is the real reason, ready to show: our API's `error` as it wrote it (with its `code`, and `fields` or `rule` when there are any), "TeamOS could not be reached: …" when no answer came, or "The server answered 502 Bad Gateway, without a reason." when an answer had no reason in our error shape. A page shows the message as it is, never "something went wrong".
- **Stores** (`teamos/store/`) are MobX stores, as Plane's are. They live in `TeamosRootStore`, which is the field `teamos` of Plane's root store (four marked lines in `store/root.store.ts`), so Plane makes them when it starts and makes them again on sign-out: nothing one person read stays for the next.
- **Hooks** (`teamos/hooks/use-teamos.ts`) hand a page a store, as Plane's `useAppTheme()` and the like do. A page reads with SWR, as Plane's do: `useSWR(key, () => store.fetch…(…))`.

The first store is the person's access: `useTeamosAccess()` reads `GET /api/teamos/workspaces/<slug>/me/` into `TeamosAccessStore`, by workspace. `can(workspaceSlug, "can_edit_chart")` (or any other permission) is false until the access is read, so a page offers a button only once our API says the person may use it; the API checks again on every request. If the access cannot be read, `getError(workspaceSlug)` says why.

The TeamOS home shows it under "Your access in this workspace": the Plane role; the person's name, role and department in the org chart, or "Not in this workspace's org chart"; each permission with a tick or a cross and where it comes from ("from your role", "from your level", "from your place in the chart", "as a workspace admin", "as someone not in the org chart"); whose work they see; and whom they may assign work to. If it cannot be read, it says "Your access could not be read:" and the reason.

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
