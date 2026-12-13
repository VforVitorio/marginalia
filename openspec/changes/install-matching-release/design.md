# Design

## Context

GitHub publishes `frontend-dist.zip` on the release tag. The installers run from `main`, which may already contain later commits. The backend serves the bundle at `frontend/dist`.

## Decisions

- Resolve the latest published tag once. Download the asset at that tag and explicitly fetch the corresponding Git tag. Check out the fetched commit with a detached HEAD.
- Extract the ZIP into a temporary directory on the same filesystem as the installation. Require a nonempty `dist/index.html` and a nonempty JavaScript asset before changing either installed component.
- Hold an installation lock during checkout and frontend replacement. Move the old bundle aside so the replacement leaves no stale assets. Restore the old bundle if switching source fails.
- Keep an existing `providers.toml` and `data/` in place. Git checkout respects tracked edits and refuses to overwrite ignored files.
- Treat the managed directory as a managed install even when it is the current directory. For other local Marginalia checkouts, use their existing build or report the development runner command if the build is missing.

## Risks / Trade-offs

There can be a short gap between a release appearing and its frontend asset being uploaded. The installer reports the missing asset and exits, so it can be rerun after upload.
