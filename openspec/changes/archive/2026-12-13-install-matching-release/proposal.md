# Proposal

## Why

The installers update backend source while keeping any existing `frontend/dist`. A v1.3 frontend omits the provider binding that the newer backend needs to run OCR jobs. First installs can also mix versions when `main` advances beyond the latest release.

## What Changes

- Install the source and prebuilt frontend from the same published release on Windows, macOS, and Linux.
- Replace the entire frontend bundle on managed installs and updates, including reruns of the same version.
- Stop before launch when the matching release cannot be installed.

## Capabilities

### New Capabilities

- `managed-installation` covers release selection, frontend replacement, and upgrade failures.

### Modified Capabilities

## Impact

The public shell installers manage the default install directory or the directory set by `MARGINALIA_DIR`. Developer checkouts keep their local source and frontend build.
