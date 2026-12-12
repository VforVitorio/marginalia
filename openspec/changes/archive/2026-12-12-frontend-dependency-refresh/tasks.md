# Tasks

## 1. Refresh the dependency graph

- [x] 1.1 Update frontend direct and transitive dependencies to the newest compatible stable versions; verify the manifest and lockfile resolve with strict peer dependencies.
- [x] 1.2 Verify `npm audit` reports no known findings and all locked packages admit Node 20.19.

## 2. Restore lint and preserve behavior

- [x] 2.1 Update effect and ref patterns without disabling Hooks rules; verify `npm run lint` passes.
- [x] 2.2 Verify Vitest and the TypeScript/Vite production build pass.
- [x] 2.3 Run the local app in a browser and inspect Import, provider popover focus, Review stream state, and Export startup for console errors or rendering regressions.