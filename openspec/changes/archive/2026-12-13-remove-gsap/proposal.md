# Proposal

## Why

The initial frontend bundle includes GSAP for a small set of transitions. Browser animations can handle the same interactions without loading the library.

## What Changes

- Use browser animations for workflow steps and the onboarding dialog.
- Remove GSAP from the frontend dependency tree.
- Compare the production bundle with v1.3.0 and verify the rendered workflow in Chromium.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. This change preserves the current interaction and reduced motion behavior, so it skips delta specs.

## Impact

Frontend workflow shell, onboarding dialog, motion helpers and npm dependencies.
