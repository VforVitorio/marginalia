# Tasks

## 1. Update and resolve dependencies

- [x] 1.1 Update Python dependency floors and regenerate `uv.lock`; verify `uv lock --check --python 3.12` succeeds.
- [x] 1.2 Add the maintained TestClient transport to the development group; verify importing FastAPI TestClient emits no Starlette deprecation warning.

## 2. Verify security and compatibility

- [x] 2.1 Export the locked production requirements and verify `pip-audit` reports no findings.
- [x] 2.2 Verify the lockfile package set against OSV and confirm known vulnerable versions are absent.
- [x] 2.3 Run backend tests, mypy, Ruff, and a real local API request using the resolved environment.