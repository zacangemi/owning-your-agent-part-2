# WHOOP integration boundary

This project uses WHOOP's browser-based OAuth authorization once, then assigns
all later token rotation to the private Python client.

```text
one-time browser consent
  -> initial refresh token
  -> private client and rotating token store
  -> read-only WHOOP API requests
  -> normalized agent payload
  -> constrained Hermes skill
```

## Private files

The following files are created at runtime outside the repository:

```text
${XDG_CONFIG_HOME:-$HOME/.config}/brevity-intelligence/whoop_client.json
${XDG_DATA_HOME:-$HOME/.local/share}/brevity-intelligence/whoop_tokens.json
${XDG_DATA_HOME:-$HOME/.local/share}/brevity-intelligence/whoop_snapshot.json
${XDG_DATA_HOME:-$HOME/.local/share}/brevity-intelligence/morning_brief_state.json
```

Directories are owner-only (`0700`) and files are owner-only (`0600`). The
client refuses loose permissions, symlinks, non-regular files, and foreign
ownership. Credentials are entered through hidden interactive prompts rather
than command-line arguments.

## Rotation behavior

The token endpoint receives `grant_type=refresh_token`, the current refresh
token, and the client credentials as form fields. A successful response replaces
the access token, refresh token, and expiry together. The replacement is flushed
to a temporary owner-only file and atomically renamed over the previous token
store while a local lock is held.

An API request reuses a current access token. If it is missing or within the
safety margin, the client rotates first. If WHOOP unexpectedly returns HTTP 401,
the client performs one synchronized refresh-and-retry. It does not loop.

## Agent boundary

The agent never reads the private files. `whoop_agent_bridge.py` returns only
normalized current measurements, explicit units, recent baselines excluding the
current record, source freshness, and interpretation guardrails. It omits OAuth
fields and the WHOOP member identifier.

The morning gate checks for a fully scored primary sleep and matching recovery.
It returns a small wake/skip decision and suppresses duplicate briefings by
acknowledging the sleep record outside the repository.

## Official references

- [WHOOP OAuth documentation](https://developer.whoop.com/docs/developing/oauth/)
- [WHOOP refresh-token tutorial](https://developer.whoop.com/docs/tutorials/refresh-token-postman/)
- [WHOOP API Terms of Use](https://developer.whoop.com/api-terms-of-use/)
- [WHOOP app approval](https://developer.whoop.com/docs/developing/app-approval/)

The integration is intended for one data owner who has explicitly authorized
the app. A public fork must use its own registered application and credentials.
The presence of this source code is not approval or endorsement by WHOOP.
