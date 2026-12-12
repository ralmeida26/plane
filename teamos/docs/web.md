# The TeamOS pages

The TeamOS pages are pages of Plane's own web app: `apps/web/teamos/`. They are built into Plane's web image and use Plane's sign-in, workspace, sidebar, header and components, so they add no service and no second app. They replace test-plane's static pages and their shared helper (`plane-app/static/lib.js`, `lib.css`): Plane already does what that helper did (the sign-in gate, choosing the workspace, the navigation, dialogs).

## How they join Plane

Two marked lines in one Plane file:

| Plane file                        | Lines                                                                                                                            |
| --------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `apps/web/app/routes/extended.ts` | `import { teamosRoutes } from "../../teamos/routes";`, and `extendedRoutes` is `[...teamosRoutes]` instead of Plane's empty list |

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

| File                                        | What it is                                                                                                                                                   |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `apps/web/teamos/routes.ts`                 | Our routes, nested in Plane's layouts. Route files are named from Plane's `app/` folder, where React Router reads them, so ours start with `../teamos/`      |
| `apps/web/teamos/app/layout.tsx`            | The layout of every TeamOS page: Plane's `AppHeader` with our header, and Plane's `ContentWrapper` around the page. Its `ErrorBoundary` shows the error view |
| `apps/web/teamos/app/header.tsx`            | The header: a breadcrumb "TeamOS" with Plane's building icon, built as Plane builds its workspace page headers                                               |
| `apps/web/teamos/app/page.tsx`              | `/:workspaceSlug/teamos`, the TeamOS home of a workspace. For now it says that the company pages appear there as they are added                              |
| `apps/web/teamos/components/page-error.tsx` | The error view, and `reasonOf(error)`, which turns an error into words                                                                                       |

Our code imports Plane's with Plane's own alias, `@/` for `apps/web/`, so ours is `@/teamos/…`. Components come from Plane's packages (`@plane/blocks`, `@makeplane/propel`), so the pages look like Plane in light and dark.

## When a page fails

A TeamOS page that fails shows "This page could not be shown" and the real reason, inside Plane's sidebar and header, with a Reload button. The reason is what the server said (the `error` of our API's error shape, after the status), or the error's own message. Plane's own error page takes the whole window and says only that something went wrong; ours never does.

## URLs

Every TeamOS page is under `/:workspaceSlug/teamos`, so none can take an address Plane uses now or later. Each feature adds its page there (`/:workspaceSlug/teamos/org-chart`, for example) by adding a route inside our layout in `teamos/routes.ts`.

## Checks

The same as Plane's web app, run from the top of the repository with Plane's pnpm version:

```bash
pnpm turbo run check:types --filter=web
pnpm --filter web exec oxlint teamos app/routes/extended.ts
pnpm --filter web exec oxfmt --check teamos app/routes/extended.ts
pnpm turbo run build --filter=web
```

CI runs the type check on every pull request (`.github/workflows/teamos-ci.yml`, "types"), and builds the web image.
