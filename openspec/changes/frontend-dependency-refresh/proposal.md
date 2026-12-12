# Proposal

## Why

The frontend lockfile contains known OSV findings. The open React and ESLint proposals are incomplete, and the current React Hooks plugin release reports seven existing effect and ref patterns as errors.

## What Changes

- Refresh the frontend manifest and lockfile to maintained stable versions compatible with Node 20.19.
- Keep React and its DOM runtime and type packages on one compatible release family.
- Update ESLint, its configuration, and the React Hooks plugin together.
- Refactor existing hook patterns to satisfy the enabled rules without suppressions.
- Keep KaTeX at the patched release compatible with the project's Node 20 workflows.

## Capabilities

### New Capabilities

None. This change updates dependencies and preserves the existing Import, Review, and Export behavior.

### Modified Capabilities

None.

## Impact

- `frontend/package.json` and `frontend/package-lock.json`
- `frontend/src` hook and effect usage
- npm audit, lint, test, typecheck, and build workflows