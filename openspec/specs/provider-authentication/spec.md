# provider-authentication Specification

## Purpose

Manage user-provided credentials for local cloud OCR providers without exposing secrets through application settings or browser state.

## Requirements

### Requirement: Keep provider API keys in protected local credential storage

The application SHALL store API keys entered through the UI in protected local credential storage. Settings responses and provider status responses SHALL expose only non-secret configuration state. If protected storage is unavailable, the application SHALL reject the key update and SHALL NOT fall back to plaintext storage.

#### Scenario: Save a cloud provider API key

- **WHEN** a user submits an API key for a cloud OCR provider
- **THEN** the application stores it in the operating system credential store
- **AND** returns provider status without returning the key

#### Scenario: Read settings after saving a key

- **WHEN** the user reads application settings after saving a provider key
- **THEN** the response does not contain the key or a reversible representation of it

#### Scenario: The operating system credential store is unavailable

- **WHEN** the application cannot use protected credential storage
- **THEN** it rejects a new key update with an actionable error
- **AND** it does not write the key to settings or another plaintext fallback

### Requirement: Migrate existing UI-entered API keys safely

The application SHALL migrate legacy UI-entered provider keys from the settings file into protected local credential storage. It SHALL remove a legacy key from the settings file only after that key has been stored successfully.

#### Scenario: A legacy key is migrated

- **WHEN** the application starts with a legacy UI-entered provider key in settings
- **THEN** it stores the key in protected local credential storage
- **AND** removes the key from the settings file

#### Scenario: A legacy key cannot be stored

- **WHEN** protected credential storage is unavailable during migration
- **THEN** the application retains the legacy key in the settings file for a later migration attempt
- **AND** does not expose it through the settings API

#### Scenario: Settings start with a UTF-8 byte order mark

- **WHEN** a valid UTF-8 settings file begins with a byte order mark and contains legacy keys
- **THEN** the application reads the settings and migrates those keys under the same rules as a file without a byte order mark

#### Scenario: The credential store accepts reads but rejects migration writes

- **WHEN** a provider's API key remains in legacy settings after a failed migration, and no usable copy is available from the protected store or manual configuration
- **THEN** the provider status reports `key_migration_pending` and tells the user to enable or unlock the OS credential store and restart the app
- **AND** neither the legacy key nor its value is returned or used for OCR

### Requirement: Preserve unreadable settings until they can be recovered

A missing settings file SHALL use defaults and permit an initial settings write. Existing settings that are unreadable, invalid UTF-8, invalid JSON, or malformed for the settings schema SHALL be left unchanged by startup migration. Reads SHALL return safe defaults. Writes to that settings file SHALL return HTTP 409 with an actionable recovery message and preserve the original bytes.

#### Scenario: Save settings after a failed read

- **WHEN** the user updates settings or selects a provider while the existing file cannot be read or validated
- **THEN** the application returns HTTP 409 and explains how to recover the existing settings file
- **AND** does not rewrite, remove, or expose the original file
