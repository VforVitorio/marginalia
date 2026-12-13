# Design

## Context

GitHub publishes `frontend-dist.zip` on the release tag. The installers run from `main`, which may already contain later commits. The backend serves the bundle at `frontend/dist`.

## Decisions

- Resolve the latest published tag once. Download the asset at that tag and explicitly fetch the corresponding Git tag. Check out the fetched commit with a detached HEAD.
- Extract the ZIP into a temporary directory on the same filesystem as the installation. Require a nonempty `dist/index.html` and a nonempty JavaScript asset before changing either installed component.
- Keep the prepared bundle and target commit in an installation journal. Move the previous frontend out of the server's path, check out the target commit, then publish the new bundle. A subsequent installer invocation completes a pending release before looking for another one. Restore the previous frontend on a checkout failure when the previous source is still clean.
- Lock a file in Git metadata and pass the open handle to the processes that change source or frontend files. A surviving child keeps the lock if its supervisor is terminated. The operating system releases it when the last holder exits, so the installer can resume a pending release. Remove the journal after the matching frontend is in place.
- Keep an existing `providers.toml` and `data/` in place. Git checkout respects tracked edits and refuses to overwrite ignored files.
- Identify the managed directory even when the working directory or the install path uses a junction. For other local Marginalia checkouts, use their existing build or report the development runner command if the build is missing.
- Check the loopback app port before changing the install. A successful TCP connection stops the update without waiting for an HTTP response.

## Risks / Trade-offs

There can be a short gap between a release appearing and its frontend asset being uploaded. The installer reports the missing asset and exits, so it can be rerun after upload.

A forced stop inside Git's checkout can leave tracked files inconsistent. The installer refuses to overwrite tracked changes during recovery; manual Git repair may be needed before another update.
