# Proposal

## Why

Marginalia currently offers local OCR and API-key cloud providers, while users with an eligible ChatGPT plan have no supported way to use that plan for OCR. OpenAI now documents Sign in with ChatGPT for local open-source applications, including image input through the public Responses API.

## What Changes

- Add an optional ChatGPT OCR provider using the official local open-source OAuth flow with dynamic client registration and explicit plan-use consent.
- Validate identity and permission before enabling OCR, protect credentials locally, and support account switching, token refresh, and sign-out revocation.
- List account-eligible models and stream image transcription through Responses API with the documented request limits.
- Bind each OCR job to its selected ChatGPT account and model so retries do not change billing context.
- Show preview and usage-limit states without automatic provider or billing fallback.

## Capabilities

### New Capabilities

- `chatgpt-plan-ocr`: Authorize local OCR requests against an eligible user's ChatGPT plan and manage the related account session.

### Modified Capabilities

None.

## Impact

Changes affect the provider API and picker, OAuth callback handling, local credential storage, the OCR engine registry and streaming adapter, dependency declarations for OIDC validation, and provider documentation. This flow is limited to the open-source local app; paid or remotely hosted distribution is outside scope. The integration remains labeled preview until a real account completes sign-in and a handwritten PDF page.
