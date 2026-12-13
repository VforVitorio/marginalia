# Proposal

## Why

Marginalia currently uses Claude Agent SDK credentials as a third-party app and labels local credential presence as a valid Claude subscription. Anthropic's current developer guidance requires products using Claude capabilities to authenticate with the user's own API key or a supported inference provider. The SDK also installs a large Claude Code executable that is not needed for image OCR.

## What Changes

- Replace the Claude Agent SDK adapter with direct Anthropic Messages API image requests authenticated by the user's API key.
- Store UI-entered provider keys in the operating system credential store and keep them out of settings responses and browser state.
- Migrate existing UI-entered keys from settings without deleting them until secure storage succeeds.
- Remove the Claude Agent SDK dependency and its MCP constraint, and declare multipart upload support directly.
- Update provider status and UI copy to describe API-key authentication.

## Capabilities

### New Capabilities

- `provider-authentication`: Secure local storage and use of user-supplied cloud provider API keys.

### Modified Capabilities

- `ocr-provider-streams`: Claude image transcription uses the Anthropic Messages stream and preserves the existing incomplete-page failure behavior.

## Impact

Changes affect provider credential storage, Claude OCR requests, provider status and key-setting endpoints, frontend provider setup, dependency resolution, and documentation. The ChatGPT plan OAuth flow is tracked separately in issue #229.
