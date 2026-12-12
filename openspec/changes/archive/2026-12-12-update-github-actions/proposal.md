# Proposal

## Why

The open Dependabot Action updates are stale. CodeQL still uses v3, scheduled for deprecation in December 2026. Setup Node and labeler also have current major releases that the existing workflows have not adopted.

## What Changes

- Update CodeQL init, autobuild, and analyze together to v4.39.6.
- Update setup-node to v7.2.0 in CI and both release workflows.
- Update actions/labeler to v7.0.0 without changing its configuration.

## Capabilities

### New Capabilities

None. This change only updates CI and release workflow dependencies.

### Modified Capabilities

None.

## Impact

- `.github/workflows/codeql.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/release-assets.yml`
- `.github/workflows/release-please.yml`
- `.github/workflows/labeler.yml`