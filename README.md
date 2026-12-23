# Owning Your Agent, Part 2

[![Repository validation](https://github.com/zacangemi/owning-your-agent-part-2/actions/workflows/validate.yml/badge.svg)](https://github.com/zacangemi/owning-your-agent-part-2/actions/workflows/validate.yml)

An inference-engineering and local-agent case study built around Qwen3.8-27B-FP8,
vLLM, Hermes Agent, and owner-authorized WHOOP sleep and recovery data.

The project has two parts:

1. qualify parent, MTP-1/2/3, and DFlash2 inference paths on two 24 GB GPUs;
2. use the selected MTP-2 configuration for a private morning briefing delivered
   through Hermes and Telegram.

The public repository contains source code, synthetic offline tests, aggregate
benchmark charts, a sanitized browser artifact, and a small set of reviewed
Telegram screenshots from the field test. It deliberately excludes OAuth
credentials, rotating tokens, raw WHOOP records, raw model traces, local
configuration, Telegram identifiers, and raw or unreviewed conversations.

## Selected deployment

- Qwen3.8-27B-FP8
- vLLM 0.28.0 for the final deployment; controlled measurements identify the
  vLLM version used for each campaign
- two RTX 3090 GPUs with tensor parallelism 2
- 131,072-token request context
- FP8 E4M3 KV cache
- official MTP with two speculative tokens
- prefix caching and chunked prefill
- Hermes Agent with a constrained WHOOP skill

## Evidence

- [Parent/MTP/DFlash2 qualification](docs/smoke-campaign/README.md)
- [Full 131K context study](docs/context-curve/README.md)
- [Agent-generated field guide](docs/field-guide/index.html)
- [Hermes token reuse and MTP chart](docs/charts/hermes-rerun-02-token-cache.svg)
- [Telegram field-test screenshots](docs/screenshots/telegram/README.md)
- [Archived Brevity Intelligence privacy-policy publication record](docs/compliance/README.md)

The exact SVGs referenced by the article are:

- [fixed-work decode throughput](docs/smoke-campaign/charts/01-decode-throughput.svg)
- [full-context decode](docs/context-curve/charts/01-full-context-decode.svg)
- [Hermes token reuse and MTP](docs/charts/hermes-rerun-02-token-cache.svg)

## Private WHOOP client

`scripts/whoop_server.py` begins after the one-time browser authorization. It:

- keeps client credentials and tokens outside the repository;
- refreshes an access token only when needed;
- persists every replacement access/refresh token pair atomically;
- serializes refresh attempts with a local file lock;
- retries one API request after an unexpected HTTP 401; and
- never prints credential values.

Install the initial values interactively:

```bash
python3 scripts/whoop_server.py configure
python3 scripts/whoop_server.py status
python3 scripts/whoop_server.py sync
```

The client stores private configuration under the current user's XDG config and
data directories with owner-only permissions. Those files must never be copied
into this repository.

`scripts/whoop_agent_bridge.py` normalizes the private snapshot for the local
agent and strips OAuth material and the WHOOP member identifier.
`scripts/whoop_morning_gate.py` detects a new scored primary sleep/recovery pair
and suppresses duplicate briefings.

## Offline validation

The tests use synthetic records and mocked HTTP responses. They do not read a
real token store or contact WHOOP.

```bash
python3 -m unittest -v \
  tests/test_whoop_server.py \
  tests/test_whoop_agent_bridge.py \
  tests/test_whoop_morning_gate.py
```

## Local model launcher

The launcher binds to loopback by default. Point it at local model and vLLM
installations at runtime:

```bash
QWEN_MODEL_PATH="$HOME/models/Qwen3.8-27B-FP8" \
VLLM_BIN="$(command -v vllm)" \
VLLM_MTP_TOKENS=2 \
./scripts/start-qwen3.8-27b-fp8-vllm.sh
```

Do not expose the endpoint beyond loopback without adding authentication and a
deliberate network-security policy.

## WHOOP notice

This is an independent, noncommercial research project. It is not affiliated
with, endorsed by, or sponsored by WHOOP. WHOOP and its metric names are the
property of their respective owner. Anyone using this code is responsible for
following the current WHOOP Developer API Terms, obtaining the data owner's
consent, protecting developer credentials, and completing any required app
review. No credential may be embedded in an open-source project.

This software provides informational wellness summaries only. It is not a
medical device and does not provide diagnosis or medical advice.

See [SECURITY.md](SECURITY.md) and [DISCLAIMER.md](DISCLAIMER.md) before use.

## License

Project-authored source and documentation are released under the
[MIT License](LICENSE). Third-party names, trademarks, APIs, models, and
dependencies remain subject to their own terms and licenses.
