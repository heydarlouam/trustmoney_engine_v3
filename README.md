# TrustMoney Engine V3

> **Project documentation status:** This is an initial project overview. The repository currently exposes no application source files for inspection, so implementation-specific behavior must be verified against the code before being documented as fact.

## Overview

TrustMoney Engine V3 is the repository for the third version of the TrustMoney trading engine.

The intended role of the engine is to own trading execution and financial calculations. Persistent application data and authoritative account/order records are handled through the platform's backend services. Market-price delivery is a separate concern and should not be confused with authentication or database persistence.

## Architecture at a glance

The following is an architectural outline, not a claim that every component is already implemented in this repository:

- **Engine core** — trading rules, order lifecycle, account calculations, and execution decisions.
- **Persistence integration** — communicates with the configured backend to load and persist authoritative application state.
- **Market-data integration** — consumes market quotes from the configured price-feed service.
- **Runtime and health** — starts and supervises application components and reports readiness.
- **Configuration** — loads environment-specific settings without embedding secrets in source code.

## Authentication and authorization

### Current verified status

Authentication behavior has **not yet been verified from this repository's source code**. The repository currently contains no inspectable application modules or authentication documentation beyond this README.

Accordingly, this document does not assume:
- which identity provider performs end-user sign-in;
- whether the engine validates user JWTs itself or receives already-authorized commands;
- whether service credentials, API keys, or bearer tokens are used between services;
- how tokens are stored, refreshed, rotated, or revoked;
- which component enforces user roles and permissions.

### Required documentation when implementation is available

The authentication design should document these boundaries explicitly:

1. **Identity** — which service authenticates end users and issues their sessions or tokens.
2. **Request authentication** — which component validates each incoming credential, including signature, issuer, audience, expiry, and permitted algorithms where applicable.
3. **Authorization** — where user ownership, role checks, and service-level permissions are enforced.
4. **Service-to-service access** — how the engine authenticates to backend services and how those credentials are scoped.
5. **Credential storage** — secret source, access controls, rotation procedure, and confirmation that secrets are not committed to Git.
6. **Token lifecycle** — issuance, expiration, refresh, revocation, and behavior when a token is missing, invalid, or expired.
7. **Failure behavior** — fail-closed behavior and safe handling of authentication errors without logging passwords, tokens, or secret values.

## Configuration and secrets

- Keep credentials out of source files, README examples, logs, and committed configuration.
- Load secrets from the deployment environment or an approved secret manager.
- Commit only a sanitized environment template (for example, .env.example) containing variable names and non-secret placeholders.
- Document the purpose and required/optional status of each setting once the actual configuration model is available.
- Rotate any credential that may have been exposed.

No credential names or token formats are specified here because they have not been confirmed from the repository source.

## Development

The repository's current source tree and dependency manifest were not available for inspection when this README was written. Installation, startup, lint, and test commands are therefore intentionally omitted rather than guessed.

Once the project files are present, add the verified commands here, including:
- supported runtime and version;
- dependency installation;
- local configuration setup;
- application startup;
- test and quality-check commands.

## Documentation maintenance

Keep this README aligned with the implementation. When authentication or runtime behavior changes, update the relevant sections in the same change and include links to the source modules and tests that prove the behavior.

---

**Verification note:** This README records the known project intent and clearly marks unverified implementation details. It must not be treated as a security audit or as proof that an authentication control exists.
