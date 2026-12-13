# Spec Delta

## Purpose

Let a user authorize local Marginalia OCR requests with an eligible ChatGPT plan through OpenAI's documented open-source application flow.

## ADDED Requirements

### Requirement: Authorize ChatGPT plan usage for OCR

The application SHALL use OpenAI's documented Sign in with ChatGPT OAuth flow for local open-source applications. Before inference, it SHALL request consent for ChatGPT plan use, validate the callback state and OIDC identity, and confirm the granted `chatgpt.tokens.use.direct` permission. A valid account sign-in without that permission SHALL NOT enable OCR.

#### Scenario: Register a new local app connection

- **WHEN** a user starts ChatGPT sign-in for a new account registration
- **THEN** the application opens the system browser using OpenAI's dynamic client registration flow
- **AND** uses a stable opaque host identifier and a loopback callback on `127.0.0.1`
- **AND** validates PKCE, state, nonce, issuer, audience, expiry, and the callback's issued client ID before accepting credentials

#### Scenario: Consent to identity but not plan use

- **WHEN** the user completes identity sign-in without granting `chatgpt.tokens.use.direct`
- **THEN** the application retains the validated account registration with OCR disabled
- **AND** tells the user that plan-use permission is required

#### Scenario: Enable plan use after an earlier decline

- **WHEN** the user explicitly enables ChatGPT plan use in settings after declining it
- **THEN** the application repeats OAuth for the saved registration and requests consent for the full scope set
- **AND** it does not force consent during ordinary sign-in

#### Scenario: Callback state or identity validation fails

- **WHEN** the callback has a mismatched state, nonce, issuer, audience, identity, or issued client ID
- **THEN** the application rejects the attempt and does not replace any saved account credentials

### Requirement: Keep ChatGPT credentials private

The application SHALL store ChatGPT tokens in protected local credential storage. Tokens, authorization codes, and the PKCE verifier SHALL NOT be returned by API responses, stored in browser storage, or written to application logs. The transient authorization URL may contain the public PKCE challenge, state, and nonce required by OAuth.

#### Scenario: Connect an account

- **WHEN** the user completes ChatGPT sign-in
- **THEN** the application keeps the tokens out of settings, API responses, browser storage, and logs
- **AND** stores them in protected local storage

#### Scenario: The encrypted account file is present but its key is missing

- **WHEN** the application cannot retrieve the credential-store key for an existing encrypted account file
- **THEN** it fails closed and preserves the encrypted file
- **AND** it does not generate a replacement key or overwrite the account file

### Requirement: Keep ChatGPT registrations isolated

The application SHALL identify each ChatGPT registration by its issued client ID and verified subject, not by email. It SHALL keep each registration's tokens and account metadata separate.

#### Scenario: Reauthorize a saved account

- **WHEN** a user signs in again to a saved ChatGPT registration
- **THEN** the application reuses that registration's issued client ID and this host's stable host identifier
- **AND** keeps other account registrations unchanged

#### Scenario: Switch accounts

- **WHEN** the user chooses another saved ChatGPT account
- **THEN** the application validates that account's credentials before making it active
- **AND** does not combine its tokens with another account's registration

#### Scenario: Two registrations have the same email address

- **WHEN** two saved ChatGPT registrations return the same email address
- **THEN** the interface keeps them as distinct accounts using their validated registration identities
- **AND** each account retains its own issued client ID and credentials

### Requirement: Refresh ChatGPT sessions safely

The application SHALL refresh each ChatGPT account session before its access token expires. It SHALL serialize refreshes for one registration and preserve unrelated registrations during concurrent account updates.

#### Scenario: Refresh a session

- **WHEN** a saved access token is near expiry
- **THEN** the application refreshes it using the same account registration
- **AND** stores the replacement refresh token and access token before using the refreshed session

#### Scenario: Two account updates happen concurrently

- **WHEN** separate registrations are refreshed, reauthorized, or signed out at the same time
- **THEN** each operation preserves unrelated account registrations
- **AND** a later write does not restore tokens removed by a completed sign-out

#### Scenario: Sign-out overlaps token refresh

- **WHEN** the user disconnects a ChatGPT account with a refresh request in flight
- **THEN** the application waits for that refresh without saving or using its replacement tokens
- **AND** attempts to revoke the saved renewable token and any distinct renewable token returned by the refresh
- **AND** reports unconfirmed revocation if any revocation attempt fails

### Requirement: Revoke a ChatGPT session on sign-out

When the user signs out, the application SHALL block new plan requests for the selected registration until sign-out finishes. It SHALL close in-flight Responses streams and wait for any active refresh before attempting revocation. It SHALL attempt to revoke the saved renewable token and any distinct renewable token returned by the refresh. It SHALL remove the selected registration's local tokens after the revocation attempts and keep other registrations unchanged.

#### Scenario: Sign out

- **WHEN** the user disconnects a ChatGPT account
- **THEN** the application stops issuing requests with that account's session
- **AND** attempts to revoke its renewable session before removing its local tokens

#### Scenario: Sign out during OCR

- **WHEN** the user disconnects a ChatGPT account with a Responses stream in flight
- **THEN** the application closes the stream before attempting revocation and emits no further deltas from it
- **AND** leaves the interrupted page incomplete with its saved account and model binding
- **AND** rejects new plan requests for that account while sign-out is in progress

#### Scenario: Remote revocation is unavailable

- **WHEN** sign-out clears local tokens but OpenAI revocation cannot be confirmed
- **THEN** the application tells the user that remote revocation was not confirmed
- **AND** does not continue using those local tokens

### Requirement: Fail closed when ChatGPT credential storage is unavailable

The application SHALL reject a ChatGPT connection when protected local credential storage is unavailable. It SHALL preserve an existing encrypted account file if its key cannot be retrieved or the file cannot be decrypted.

#### Scenario: Protected credential storage is unavailable

- **WHEN** the application cannot store ChatGPT credentials in protected local storage
- **THEN** it rejects the connection and does not persist tokens in plaintext

### Requirement: Use account-eligible models and stream OCR images

The application SHALL list models available to the active ChatGPT account and display each model's display name while retaining its account-specific slug for inference. It SHALL send OCR image requests to the public Responses API using the user's access token. Each request SHALL use `store: false`, `stream: true`, and an input array containing the image and transcription instructions. The application SHALL treat a stream as successful only after `response.completed`.

#### Scenario: Transcribe a page with an eligible model

- **WHEN** the user starts OCR with ChatGPT plan usage enabled and a model listed for the active account
- **THEN** Marginalia streams text deltas into the current page
- **AND** marks the page complete only after the Responses stream completes successfully

#### Scenario: The user changes ChatGPT accounts

- **WHEN** the active ChatGPT account changes
- **THEN** the application refreshes the model list using that account's access token
- **AND** does not offer a model list cached for another account

#### Scenario: Model options are shown

- **WHEN** a model picker is shown for the active account
- **THEN** the interface displays each model's display name
- **AND** requests use the matching account-eligible model slug

#### Scenario: Responses stream fails or ends early

- **WHEN** the Responses API sends an error, reports an incomplete or failed response, or closes without `response.completed`
- **THEN** Marginalia leaves the page incomplete and available for retry

### Requirement: Explain plan use and preserve billing choice

The interface SHALL identify when OCR uses the user's ChatGPT plan and provide a link to ChatGPT usage settings. If OpenAI declines access, reports an eligibility problem, or reaches a usage limit, the interface SHALL explain the returned state and SHALL NOT silently switch to another provider or billing path.

#### Scenario: ChatGPT plan usage is active

- **WHEN** the active OCR provider uses the ChatGPT plan
- **THEN** the interface labels that plan use and links to ChatGPT usage settings

#### Scenario: Plan-use permission is granted for the first time

- **WHEN** the user first enables ChatGPT plan usage in Marginalia
- **THEN** the interface confirms that eligible OCR requests use the user's ChatGPT plan
- **AND** links to ChatGPT usage settings
- **AND** does not repeat the confirmation on later sign-ins

#### Scenario: An OCR job uses a different account from the global selection

- **WHEN** a job is bound to one ChatGPT registration and the active account changes in settings
- **THEN** Review continues to display the account label bound to that job
- **AND** does not imply that the job is using the newly selected account

#### Scenario: The user's ChatGPT usage limit is reached

- **WHEN** the Responses API returns a ChatGPT plan usage-limit error
- **THEN** the application pauses ChatGPT OCR and links to ChatGPT usage settings
- **AND** does not retry the page with another provider

#### Scenario: OpenAI denies eligibility or plan permission

- **WHEN** the account or workspace is not eligible for direct plan usage
- **THEN** the application shows the restriction and keeps the selected billing path unchanged

#### Scenario: The saved ChatGPT provider is unavailable

- **WHEN** a job is bound to ChatGPT but its saved account or provider configuration is unavailable
- **THEN** Marginalia keeps the job incomplete and asks the user to restore or explicitly change its provider
- **AND** does not select another provider automatically

#### Scenario: Usage availability is temporarily unavailable

- **WHEN** OpenAI reports temporary usage unavailability
- **THEN** the application preserves the account credentials and incomplete page
- **AND** offers a bounded retry without switching the provider or billing path
