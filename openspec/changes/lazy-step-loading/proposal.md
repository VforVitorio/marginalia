# Proposal

## Why

The Import screen downloads Review's Markdown and KaTeX code at startup. The build measured in [#206](https://github.com/VforVitorio/marginalia/issues/206) put 788.95 kB of JavaScript (244.42 kB gzip) in the entry chunk, above Vite's 500 kB warning threshold.

## What Changes

- Load Import at startup when there is no saved active job. Fetch Review or Export when the app needs to show that step, including when restoring Review for a saved job.
- Show an accessible loading status in the step area while the selected step loads.
- Keep the active job and provider settings available throughout navigation.
- Measure initial JavaScript transfer and chunk sizes before and after the change.

## Capabilities

### New Capabilities

- `workflow-step-loading` covers when the app loads each step and what the user sees while it waits.

### Modified Capabilities

None.

## Impact

The frontend app shell and production bundle.
