# Tasks

## 1. Install a matching release

- [x] 1.1 Resolve one release tag and use its source and prebuilt frontend on each platform.
- [x] 1.2 Stage and validate the frontend before replacing the old bundle. Preserve local data and configuration.
- [x] 1.3 Keep the local checkout path and stop before launch when the selected frontend cannot be installed.

## 2. Verify installer behavior

- [x] 2.1 Run both installer entry points against an isolated v1.3 install and a newer release fixture with unreleased commits on `main`.
- [x] 2.2 Verify that missing or invalid assets leave the prior install and data intact and block launch.
- [x] 2.3 Verify a clean install and a developer checkout with a local build. Validate the OpenSpec change.
- [x] 2.4 Verify forced interruption before checkout and after frontend publication, then recover the staged release without downloading it again.
- [x] 2.5 Verify managed install detection through a Windows junction in PowerShell 5.1 and 7, and confirm both entry points stop when the app port accepts a TCP connection without an HTTP response.
- [x] 2.6 Terminate the installer supervisor while its checkout child is paused, then verify that a competing installer cannot enter until the child exits.
