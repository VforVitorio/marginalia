# managed-installation Specification

## Purpose

Keep managed installations aligned with a published release while preserving user data and local checkout behavior.

## Requirements

### Requirement: Managed installs use one published release

The installers SHALL use the Git source and `frontend-dist.zip` from the same latest published tag for managed installs and updates. They SHALL validate the bundle before replacing `frontend/dist` and preserve existing provider configuration and runtime data.

#### Scenario: Install with unreleased commits on main

- **WHEN** a managed installation starts while `main` contains commits newer than the latest published release
- **THEN** the installed source matches the release tag and the installed frontend comes from the asset attached to that tag

#### Scenario: Upgrade with an existing v1.3 bundle

- **WHEN** a managed installation already has a v1.3 bundle and a later release is available
- **THEN** the installer replaces the whole bundle, including removal of stale assets
- **AND** the app starts after the matching source and frontend are in place
- **AND** existing `providers.toml` and files in `data/` are preserved

#### Scenario: The matching frontend is unavailable or invalid

- **WHEN** the archive for the selected release cannot be downloaded, extracted, or validated
- **THEN** the installer reports the error and exits before changing the installed source or frontend
- **AND** it does not start the app

#### Scenario: An update is interrupted during replacement

- **WHEN** an installer is terminated after a release is staged and replacement begins
- **THEN** the old frontend is unavailable while source and frontend could differ
- **AND** the next installer invocation completes the staged release before launch

#### Scenario: A checkout process survives its supervisor

- **WHEN** the installer supervisor is terminated while a child process is still changing the installation
- **THEN** a competing installer stops before changing the source or frontend
- **AND** the lock releases once the child exits so a later invocation can resume the staged release

#### Scenario: The app port accepts a connection before an update

- **WHEN** a managed update starts and a server accepts a TCP connection on the local port used by the app
- **THEN** the installer asks for the server to be stopped and leaves the installation in place

#### Scenario: The configured Windows install path is a junction

- **WHEN** the current Windows checkout is the managed installation and `MARGINALIA_DIR` points to it through a junction
- **THEN** the PowerShell installer takes the managed update path

### Requirement: Source checkouts keep their local build

The installers SHALL use local source and assets when run from a Marginalia checkout outside the configured managed install directory.

#### Scenario: Run from a developer checkout

- **WHEN** a developer invokes the installer from a checkout with a local frontend build
- **THEN** the installer leaves the checkout and its build in place and starts the app

#### Scenario: The local build is missing

- **WHEN** a developer invokes the installer from a checkout without a local frontend build
- **THEN** the installer reports the command to build and run that checkout and exits before launch
