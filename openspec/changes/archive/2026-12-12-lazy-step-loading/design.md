# Design

## Context

`App.tsx` controls step navigation, the active job and provider settings. Only Review imports the Markdown editor, which brings the Markdown plugins and KaTeX stylesheet into the build.

## Goals / Non-Goals

Place the import boundary at the workflow step. Keep navigation, data fetching and the Vite warning threshold as they are.

## Decisions

- Define module-scope React lazy components for Review and Export. Each imports its existing step module when React first renders it. A boundary inside Review would defer the editor but leave the Review screen in the entry bundle.
- Put one Suspense boundary inside the step container around Review and Export. A text status identifies the requested step while it loads. The shell, Import and the focus and animation container stay outside this boundary so provider controls and navigation are still usable.
- Keep job and settings state in `App` and pass it through the existing step props. A saved active job opens Review directly and uses the same loading status. Review still controls export readiness and blocks navigation during saves. Export still uses the shared settings callbacks.

## Risks / Trade-offs

The first visit to either deferred step adds a network request. The status covers that wait, and React reuses the loaded module on later visits. A rejected module request follows the existing app error boundary and reload action.
