# Tasks

## 1. Secure credential storage

- [x] 1.1 Add a small OS credential-store wrapper and verify storing, reading, replacement, deletion, and unavailable-backend errors with focused tests.
- [x] 1.2 Migrate legacy UI-entered API keys idempotently and verify settings are rewritten only after all migrated keys are safely stored.

## 2. Remove secret exposure from settings and provider setup

- [x] 2.1 Remove API keys from the settings response and frontend type; verify old settings load, migration failures retain the source file, and API responses never contain secrets.
- [x] 2.2 Route provider key updates and engine configuration through secure credential storage; verify Claude and Gemini status does not return keys.

## 3. Replace Claude OCR transport

- [x] 3.1 Implement the Anthropic Messages image stream adapter and verify successful deltas, provider errors, transport interruption, and missing API keys against a local HTTP server.
- [x] 3.2 Update Claude reachability/status and provider UI copy; verify an invalid key, missing key, and ready key show accurate next steps.

## 4. Remove unnecessary install weight

- [x] 4.1 Remove claude-agent-sdk and its MCP constraint, add direct multipart support, regenerate uv.lock, and verify frozen dependency resolution.
- [x] 4.2 Run a clean production sync and verify the Claude SDK and executable are absent while PDF upload routes still register.

## 5. Integrate and document

- [x] 5.1 Update provider configuration examples and architecture documentation; verify every documented auth path matches the implementation.
- [x] 5.2 Run backend and frontend required checks, then exercise import, local OCR, review, and Markdown export through the real app and verify no secrets appear in responses or logs.
