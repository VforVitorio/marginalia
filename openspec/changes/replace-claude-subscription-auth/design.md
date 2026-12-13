# Design

## Context

`ProviderConfig` already carries cloud API keys into the backend engine, but UI-entered keys currently live in `Settings.api_keys` and are serialized by the settings endpoint. Claude is a special case backed by `AgentSDKEngine`, while the remaining cloud providers use `OpenAICompatEngine`. The new behavior must continue to fit the existing OCR engine protocol and SSE job lifecycle.

## Goals / Non-Goals

**Goals:**

- Use a platform credential store for UI-entered cloud API keys.
- Keep secrets out of settings models and API responses.
- Migrate existing UI keys before removing them from settings.
- Replace the Claude SDK with a direct, streaming Anthropic Messages adapter.
- Reduce the default dependency and install footprint without losing multipart uploads.

**Non-Goals:**

- Implement ChatGPT OAuth in this issue; issue #229 owns it.
- Add Claude subscription login or use Claude Code credentials.
- Change the OCR job, SSE event, or retry contract.
- Add a plaintext fallback when an OS credential store is unavailable.

## Decisions

1. Use Python `keyring` to access the Windows Credential Locker, macOS Keychain, or a supported Linux Secret Service backend. Wrap reads/writes behind one small provider credential module. Reject writes when the selected backend is unavailable or has no secure backend; do not silently use a plaintext backend.
2. Remove UI API keys from the `Settings` model. During startup migration, read legacy `api_keys` directly from the JSON file, store all keys first, then atomically rewrite settings without that field. If migration fails, retain the legacy file and keep its keys out of API responses; status must explain that secure storage is unavailable. Re-running migration is safe.
3. Keep static `providers.toml` API keys as the existing explicit configuration path. UI keys in the credential store override them. This avoids changing the seed configuration format while removing secrets from mutable settings responses.
4. Implement Claude through the existing `httpx` dependency and the public Messages API. Send the PNG as a base64 image block, keep the selected model and system prompt, and yield only text deltas. A successful `message_stop` is required; API errors, refusal/incomplete endings, or transport closure fail the page through the existing typed stream failure.
5. Probe Claude with its public model lookup endpoint using the configured API key. Keep the configured default model as its picker choice; do not add a separate Claude catalogue in this change.
6. Remove `claude-agent-sdk` and the MCP constraint after confirming no remaining runtime imports require them. Add `python-multipart` directly because FastAPI file/form endpoints use it independently. Keep the OCR loop and page persistence unchanged.

## Risks / Trade-offs

- Linux installations without a Secret Service backend cannot store UI keys. Show a clear setup error; users can install a supported desktop keyring or use an explicitly configured provider key file.
- Credential migration cannot be rolled back into plaintext settings automatically. If an older app version is restored, the user may need to re-enter API keys through its supported settings flow.
- Anthropic model access and account quota can vary. Preserve provider error details only after redacting secrets and keep failed pages retryable.
- The Anthropic API path cannot be live-tested without a user API key. Validate its request and SSE handling against a local deterministic server, then leave real-account verification as a release limitation.

## Migration Plan

1. Add secure credential storage and idempotent migration while the existing `Settings.api_keys` field still exists internally.
2. Verify migration success and secret-free API responses, then remove `api_keys` from the public Settings model and frontend contract.
3. Replace the Claude SDK adapter and status probe with Anthropic Messages API requests.
4. Remove the SDK dependency and MCP constraint, add direct multipart support, regenerate the lockfile, and compare clean install size.
5. Keep the old settings keys untouched if credential-store migration fails; ask the user to configure a supported credential store or re-enter the key.

## Settings recovery

Settings are decoded as UTF-8 with an optional byte order mark and validated before migration or
replacement. Missing settings can be initialized. A failed read of an existing file returns defaults
to readers and blocks update routes with HTTP 409 so the original bytes remain available for recovery.
A legacy key that could not be moved to a readable credential store leaves that provider in
`key_migration_pending` when no protected or manually configured key is available. The UI offers
an OS credential store and restart hint without making the legacy key available to OCR.
