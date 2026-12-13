# Tasks

## 1. Install a matching release

- [x] 1.1 Resolve one release tag and use its source and prebuilt frontend on each platform.
- [x] 1.2 Stage and validate the frontend before replacing the old bundle. Preserve local data and configuration.
- [x] 1.3 Keep the local checkout path and stop before launch when the selected frontend cannot be installed.

## 2. Verify installer behavior

- [x] 2.1 Run both installer entry points against an isolated v1.3 install and a newer release fixture with unreleased commits on `main`.
- [x] 2.2 Verify that missing or invalid assets leave the prior install and data intact and block launch.
- [x] 2.3 Verify a clean install and a developer checkout with a local build. Validate the OpenSpec change.
