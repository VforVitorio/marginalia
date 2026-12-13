# Tasks

## 1. Secure local account vault

- [x] 1.1 Rebase after issues #230 and #237; add direct `cryptography` and `PyJWT[crypto]` dependencies, regenerate `uv.lock`, and verify frozen resolution on Windows and Linux.
- [x] 1.2 Add the Fernet-encrypted ChatGPT account vault with a small keyring-held master key; verify atomic writes, account isolation, cross-account updates, missing-key and invalid-ciphertext failures, and preservation of existing encrypted data.

## 2. OAuth registration and callback

- [x] 2.1 Implement the short-lived loopback callback listener, dynamic registration, S256 PKCE, state and nonce handling; verify one-time callbacks, expiry, cancellation, cache headers, and absence of callback query values from logs.
- [x] 2.2 Validate OpenAI JWKS signature and OIDC claims, issued client ID, subject, and granted plan-use scope; verify wrong signature, issuer, audience, nonce, state, and scope are rejected while a valid identity without plan scope remains saved but disabled.
- [x] 2.3 Support first consent, explicit re-consent, and returning-account sign-in; verify an earlier decline does not enable OCR or force consent during ordinary reauthorization.

## 3. Account and session lifecycle

- [x] 3.1 Add API and UI for listing distinct registrations, selecting an account, and connecting another account; verify duplicate emails remain separate and no tokens are returned.
- [x] 3.2 Add per-account refresh serialization and single-process account-vault updates; verify concurrent account mutations cannot lose another registration or replace a newer token set.
- [x] 3.3 Add sign-out revocation and local token removal. Verify other registrations remain intact and unconfirmed remote revocation is reported.
- [x] 3.4 Block new plan requests during sign-out and close active Responses streams before revocation. Add a regression test that checks stream closure and rejects deltas after sign-out.
- [x] 3.5 Include renewable tokens returned by an in-flight refresh in the sign-out result without saving them. Add a regression test for unconfirmed revocation of a rotated token.

## 4. ChatGPT OCR provider

- [x] 4.1 Add the built-in provider and account-specific model list; verify existing installations see it, ineligible models are filtered, display names map to the right slugs, and model order is preserved.
- [x] 4.2 Implement image OCR through public Responses API with `store=false` and `stream=true`; verify text deltas, completion, refusal, failed/incomplete responses, HTTP errors, and early stream closure against a local server.
- [x] 4.3 Map authorization, eligibility, quota, and temporary usage errors to explicit states; verify no path falls back to another provider or billing method.

## 5. Integrate and verify

- [x] 5.1 Add provider-picker account, preview, first-use consent, usage-limit, and recovery states; display the job-bound account label in Review; verify keyboard use and that ChatGPT never shows the generic API-key input.
- [x] 5.2 Run backend and frontend required checks, then exercise the real app from PDF import through a deterministic local OAuth/Responses fixture, Review reload, and Markdown export; verify job resume stays bound to its original account and model.
- [ ] 5.3 Attempt one real account sign-in and handwritten PDF page only when the user session is available; record it as unverified if no live account test is completed.

No live ChatGPT account session was used. The integration remains in preview.
