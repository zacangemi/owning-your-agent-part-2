# Public project log

This log records publication-safe milestones. Raw terminal output, private
health records, OAuth material, local paths, network addresses, Telegram
identifiers, and unredacted conversations are intentionally omitted.

## 2026-08-23 — Direct inference qualification

- Qualified parent, official MTP-1/2/3, and an experimental DFlash2 path.
- Ran the same text, repeated-prefix, and vision workload for every scored arm.
- Selected MTP-2 as the conservative Hermes configuration: faster than the
  parent while retaining prefix reuse, vision, and useful memory headroom.

## 2026-08-24 — Full-context study

- Completed 144 measured requests across 12 exact context anchors.
- Reached the 131,072-token request ceiling for parent and all three MTP depths.
- Kept the deployment ceiling at 131K rather than trading away the observed
  memory margin for a larger advertised context.

## 2026-08-27 — Corrected Hermes campaign

- Discovered that an output-token reservation caused server rejection before
  the intended compaction threshold.
- Corrected the local provider setting and reran the complete campaign.
- Captured 251 successful chat requests, proactive compaction, prefix reuse,
  MTP acceptance, tool work, browser validation, vision review, and post-
  compaction sentinel recall.
- Preserved the initial invalid run and the corrected result as separate
  evidence rather than retroactively relabeling the first campaign.

## 2026-08-28 to 2026-08-29 — Private WHOOP boundary

- Implemented rotating OAuth token ownership with atomic replacement, a local
  refresh lock, expiry tracking, and one bounded HTTP 401 retry.
- Kept credentials, token state, and health snapshots outside the project tree.
- Added a deterministic agent bridge that removes member and OAuth fields.
- Added a constrained Hermes skill and verified current-data questions locally.

## 2026-08-30 — Telegram and unattended automation

- Connected the local Hermes gateway to a restricted Telegram bot.
- Verified text, tool use, follow-up questions, and image input with vision and
  MTP-2 enabled together.
- Added a ten-minute deterministic gate that wakes the model only for a new
  fully scored primary sleep and matching recovery.
- Upgraded the deployed inference environment to vLLM 0.28.0 and revalidated
  model discovery, text, reasoning parsing, tool calls, and vision. Historical
  benchmark results remain labeled with the runtime that produced them.

## 2026-08-31 — First unattended field result

- The overnight model service remained available.
- The gate detected the first newly scored morning event and delivered exactly
  one Telegram briefing without manual intervention.
- Later polling checks stayed silent for the acknowledged sleep.
- Review of follow-up conversations identified interpretation issues that are
  now encoded as guardrails: WHOOP's sleep-debt contribution must not be
  mislabeled as total nightly shortfall, and the model must not promise that a
  speculative schedule will clear accumulated debt.

## 2026-09-01 — Reviewed field-test evidence

- Published six owner-approved Telegram screenshots documenting the unattended
  briefing and subsequent data questions.
- Removed embedded EXIF/XMP metadata and used descriptive, identifier-free file
  names before committing the images.

## Publication boundary

- Public: source code, synthetic tests, aggregate charts, sanitized reports, a
  benchmark-only browser artifact, and the reviewed field-test screenshots.
- Private: credentials, token stores, health snapshots, raw traces, runtime
  logs, Telegram identifiers, and all raw or unreviewed conversations.
