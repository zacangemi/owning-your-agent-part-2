# Security and privacy

Do not open an issue containing credentials, tokens, raw WHOOP responses,
health measurements, Telegram identifiers, private chat screenshots, local IP
addresses, or filesystem paths that identify a person or machine.

The following material must remain outside the repository:

- WHOOP Client IDs, Client Secrets, authorization codes, Access Tokens, and
  Refresh Tokens;
- Telegram bot tokens, user IDs, chat IDs, and unredacted conversations;
- Hermes environment/provider/profile configuration;
- raw WHOOP snapshots and morning-event state;
- raw run traces, HTTP headers, cookies, vault exports, and runtime logs; and
- screenshots that have not been flattened, visually reviewed, and stripped of
  metadata.

Before publishing a fork, rotate any credential that was ever pasted into a
chat, terminal transcript, draft, or debugging tool. Scan the complete Git
history as well as the current tree.

The WHOOP client expects secret and token files to be owned by the current user,
mode `0600`, and located inside owner-only (`0700`) directories. It rejects
symlinks, non-regular files, foreign ownership, and loose permissions.
