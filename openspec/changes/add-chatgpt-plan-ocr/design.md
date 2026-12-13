# Design

## Context

The app serves its UI and API from one Uvicorn process bound to `127.0.0.1:8000`. OCR providers are selected in settings and built through the registry when a job stream starts. Issue #230 adds the generic OS credential-store functions `read_secret`, `write_secret`, and `delete_secret`; issue #237 will persist a provider, model, and account binding with each OCR job.

OpenAI's Sign in with ChatGPT flow is documented for local open-source applications. It uses a dynamically issued client ID and the public Responses API. The flow is still a preview and has request-field and usage restrictions.

## Goals / Non-Goals

**Goals:**

- Use only OpenAI's documented local open-source OAuth and public Responses API flow.
- Keep OAuth credentials encrypted at rest and isolated by registration and verified identity.
- Prevent log, browser-storage, callback, and account-switch leakage.
- Bind every OCR page in a job to the same selected ChatGPT account and model.
- Surface permission, eligibility, and usage-limit states without changing providers or billing paths.

**Non-Goals:**

- Use Codex CLI sign-in, ChatGPT private backend endpoints, an API key, or an OpenAI partner API key.
- Support paid or remotely hosted Marginalia services.
- Store ChatGPT conversations or use Responses conversation state.
- Retry failed OCR indefinitely or switch providers automatically.

## Decisions

1. Use the documented SIWC dynamic registration. Generate and persist a stable `urn:uuid:` host ID before first sign-in. Use `dynamic_agent_client` and the consistent app name hint for new registrations; reuse the issued client ID for existing registrations. Request the documented identity and plan-use scopes. Omit `id_token_hint` so no ID token is placed in the authorization URL; use the optional login hint for account recognition. Keep the PKCE verifier server-side; the public challenge, state, and nonce appear only in the transient authorization URL.
2. Start a temporary standard-library callback server on `127.0.0.1` with an ephemeral port and the fixed `/auth/callback` path. Its request handler will not log the request line, will accept one callback for a short-lived state, and will return a minimal `Cache-Control: no-store` page with no external resources. This keeps authorization codes and state out of Uvicorn access logs. The frontend receives only the authorization URL and public attempt status, then opens the system browser.
3. Validate each callback against its pending state and PKCE verifier. Exchange the code with the callback's issued client ID, exact redirect URI, and `resource=https://api.openai.com/v1`. Verify the ID token signature from OpenAI's published JWKS and check issuer, audience, expiry, nonce, and subject. Reauthorization may omit a returned client ID, in which case retain the client ID bound to the pending attempt; reject any different returned ID. Enable OCR only when the token response includes `chatgpt.tokens.use.direct`.
4. Store the account vault in `data/chatgpt/accounts.enc`, encrypted with Fernet. Store only the small Fernet key in the OS credential store added by #230. Declare `cryptography` directly because the app imports Fernet, and `PyJWT[crypto]` directly for JWKS signature verification. Write the encrypted document through an atomic replacement. Never put the full token record in one Windows credential entry: Credential Manager limits the credential blob size. If the key is missing or decryption fails while the encrypted file exists, fail closed and preserve the file. Store the host ID, registrations, account metadata, scopes, expiries, and tokens in the encrypted vault.
5. Identify registrations by the pair of issued client ID and verified subject, not by email. This keeps two registrations with the same email separate. Use the `Settings.active_provider_account_id` setting added by issue #237; keep tokens and ID tokens out of settings and API responses. Persist the job's account registration in `JobRecord.account_id`, so reconnects and retries keep their original account. Use atomic replacement and serialize vault writes with a lock in the single local Uvicorn process. The vault lock, per-account refresh locks, and active request tracking are all in memory and cover only that process. Compare the saved session with the original before committing rotated tokens. Discard a refresh that loses this comparison. If identity is valid but plan-use scope is absent, retain the account registration in a disabled state for explicit re-consent.

   Sign-out blocks new plan requests for the account and cancels its open Responses streams. The task that owns each stream closes it even if the OCR consumer is paused between deltas. Sign-out waits for those streams to close and for pending model lookups and token refresh to finish. A refresh already in flight hands its renewable token to sign-out without saving it. Sign-out attempts revocation through OpenID discovery for the saved token and any distinct token returned by refresh. It then removes the selected registration's local tokens and reports unconfirmed revocation if any attempt failed.
6. Add ChatGPT as a built-in provider in provider resolution, not only to `providers.example.toml`, so current installations see it without replacing their existing local provider file. It accepts no API key. Model discovery calls `GET /v1/models`, filters to `visibility == "list"`, preserves server ordering, displays `display_name`, and sends the matching slug for inference.
7. Use a dedicated ChatGPT Responses adapter. Send the PNG as a data URL with the transcription text in an input array, and set only the documented `store=false` and `stream=true` controls plus supported model/input/instructions. Omit unsupported ChatGPT-plan request fields. Yield text deltas, reject `response.failed`, `response.incomplete`, SSE errors, and transport closure, and succeed only after `response.completed`.
8. Persist the provider, model, and registration account ID on each OCR job through issue #237. A missing saved provider or account is an explicit error. The registry must not fall back to the first provider when an explicit saved selection is unavailable.
9. The UI shows the active account, distinct registrations, the display name for each model, a preview badge, and a one-time confirmation after plan-use permission is granted. Review resolves a job's saved account ID to its account label and keeps showing that label when global account settings change. Offer explicit re-consent only when the user asks to enable plan use. Link usage errors to `https://chatgpt.com/settings/usage`; preserve the incomplete page and selected billing path on quota, eligibility, and temporary availability errors.

## Risks / Trade-offs

- SIWC is a preview and may change. Keep the adapter narrow and treat the preview error codes explicitly.
- Using ChatGPT plan usage consumes the same account quota as other eligible apps. Show this before the first OCR request and provide a usage link.
- If the OS credential store loses its key, an encrypted account file cannot be recovered. Preserve the file and require a new sign-in instead of replacing its key.
- A callback server must expire and close on success, denial, timeout, or cancellation. Tests must verify one-time state and no logging of callback query values.
- No real ChatGPT account is included in CI. Use deterministic local OAuth, JWKS, token, model, and Responses fixtures; report live subscription OCR as unverified until an authorized manual run completes.

## Migration Plan

1. Rebase this issue branch after #230 so the generic OS credential-store functions are available.
2. Rebase after #237 so new and resumed jobs carry an immutable provider, model, and account binding.
3. Add the encrypted account vault and callback flow, then test invalid state, identity, scope, refresh rotation, revocation, and unavailable credential storage.
4. Add the ChatGPT provider and Responses adapter, then exercise model selection and partial-stream failures against a local deterministic server.
5. Run the full app flow in Chromium. If a real ChatGPT sign-in and handwritten page are available, verify the live preview flow without logging tokens; otherwise keep that limitation visible in release notes.
