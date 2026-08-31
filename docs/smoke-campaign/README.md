# What the Qwen3.8 parent/MTP/DFlash2 smoke test proved

## Executive answer

The test qualified the official Qwen3.8-27B-FP8 checkpoint on two RTX 3090s before Hermes was added. All five scored server modes completed the same seven-request workload, including vision. MTP materially increased decode while preserving prefix reuse and reasonable 131K headroom. DFlash2 was fastest, but its different runtime, nearly exhausted VRAM, weak draft acceptance, and zero prefix-cache hits make it a poor first Hermes configuration.

**Recommended first Hermes mode: MTP-2.** It delivered 74.23 t/s (+53.69% versus parent), passed vision, retained 257,960 tokens of reported KV capacity, reused 6,400 prefix tokens, and logged no thermal-slowdown samples.

![Fixed-work decode throughput](charts/01-decode-throughput.svg)

## What was actually tested

Each arm started from a cold vLLM process and ran:

1. A 498-input-token / 64-output-token warmup.
2. Three identical 498-input-token / 256-output-token fixed-decode requests.
3. An identical 8,018-input-token / 64-output-token request twice: cold, then warm, to test prefix reuse.
4. One local-image vision request with 3,925 prompt tokens and 96 generated tokens.

Every request used the same seed and checkpoint sampler: temperature 1.0, top-k 20, and top-p 0.95. All arms used TP=2, a 131,072-token server context, FP8 E4M3 KV cache, prefix caching, chunked prefill, an 8,192 max-token scheduler batch, and a four-sequence ceiling.

The stable parent and MTP arms used vLLM 0.27.1 with a 0.92 GPU-memory cap. DFlash2 required an isolated exact-merge vLLM build and a 0.96 cap. Therefore DFlash2 is a feasibility result, not a controlled same-runtime comparison.

## Decode speed and marginal return

Parent decode was 48.30 t/s. MTP-1 reached 61.99, MTP-2 reached 74.23, and MTP-3 reached 81.48 t/s. The second speculative position added another 12.24 t/s over MTP-1; the third added only 7.25 t/s over MTP-2. That is the first visible sign of diminishing return.

DFlash2 reached 92.35 t/s, 10.88 t/s above MTP-3, but its operating conditions and memory footprint were different.

## Did decode degrade over time?

![Short-run decode stability](charts/02-short-run-decode-stability.svg)

No meaningful short-run degradation was measured. The first-to-third repeated-request changes were:

| Variant | Rep 1 | Rep 2 | Rep 3 | Rep 1→3 | CV | Linear slope* |
|---|---:|---:|---:|---:|---:|---:|
| Parent | 48.319 | 48.297 | 48.285 | -0.069% | 0.029% | -0.180 t/s/min |
| MTP-1 | 61.836 | 61.987 | 62.046 | +0.338% | 0.142% | +1.411 t/s/min |
| MTP-2 | 74.229 | 74.211 | 74.240 | +0.015% | 0.016% | +0.081 t/s/min |
| MTP-3 | 81.378 | 81.476 | 81.507 | +0.159% | 0.068% | +1.073 t/s/min |
| DFlash2-7 | 92.196 | 92.354 | 92.442 | +0.268% | 0.111% | +2.469 t/s/min |

\*The slope is fitted to only three points spanning 6–11 seconds. It describes this smoke sequence only and must not be extrapolated. Parent declined by just 0.033 t/s from first to third request; the other arms were flat or slightly faster. Those changes are measurement noise/warm-state variation, not evidence of sustained improvement.

To measure real linear degradation, the next test must issue the same request continuously for at least 30–60 minutes while recording decode, temperature, clocks, power-limit state, and cumulative context at fixed intervals.

## Why acceptance falls as speculation gets deeper

![Speculative-token acceptance](charts/03-speculative-acceptance.svg)

MTP does not make the parent model itself cheaper. A small draft head predicts future tokens; the full parent verifies them in groups. Accepted drafts let the server advance by more than one token per parent pass. Rejected drafts are discarded.

MTP-2 accepted 69.37% overall: 80.63% at draft position one and 58.11% at position two. MTP-3 fell to 61.38% overall because its third position was accepted only 47.31% of the time. DFlash2 proposed seven positions, but overall acceptance was only 29.35% and its seventh position was accepted 11.43% of the time.

This explains why speed keeps rising while each extra speculative position becomes less efficient.

## Prefix caching—the agent-specific result

![Prefix cache cold and warm TTFT](charts/04-prefix-cache.svg)

Hermes repeatedly sends a large stable system/tool prefix. Prefix caching can avoid recomputing that shared beginning. In this isolated repeat:

- Parent TTFT fell from 3.785s to 0.123s and logged 7,840 hit tokens.
- MTP-2 fell from 3.835s to 0.823s and logged 6,400 hit tokens.
- DFlash2 changed only from 3.849s to 3.820s and logged zero hit tokens.

That failure matters more to a long-running agent than DFlash2's extra 10.88 t/s of short decode.

## The speed–memory–context trade

![Speed versus capacity](charts/05-speed-capacity-vram.svg)

The parent exposed 294,183 tokens of total KV capacity. MTP-2 reduced that to 257,960 (12.3% less) while raising decode by 53.7%. MTP-3 reduced it to 248,631. DFlash2 fell to 136,339, only 1.04 simultaneous 131K requests by vLLM's estimate.

Peak request VRAM was roughly 22,387 MiB/GPU for parent, 22,971 for MTP-2, 22,955 for MTP-3, and 24,087 for DFlash2. With 24,127 MiB reported on each card, DFlash2 left approximately 40 MiB at peak—smoke-test success without production headroom.

## Vision compatibility

![Text and vision decode](charts/06-text-vision.svg)

Vision completed in every arm, which resolves the central feasibility question: this Qwen3.8 checkpoint can use vision and MTP together in the tested vLLM path. The vision request was not the same shape as the text decode request, so the paired rates are compatibility observations—not a controlled estimate of vision overhead.

For DFlash2, vLLM warned that the drafter could not consume external multimodal embeddings. The full target model still processed the image while the draft model received text-only input. That is a partial optimization path, not full multimodal draft support.

## Thermals and power

![Peak thermals and power](charts/07-thermals-power.svg)

Both GPUs reached 100% utilization and approximately 348–349 W in every arm. Peak core temperatures remained between 51°C and 58°C. MTP-3 recorded three software-thermal-slowdown samples, but no arm recorded hardware thermal slowdown. Because these were short runs, this is a boundary signal—not a heat-soak verdict.

## What the test proves—and what it does not

### Proven

- The official Qwen3.8-27B-FP8 target loads at 131K on two RTX 3090s with FP8 E4M3 KV.
- Parent, MTP-1, MTP-2, and MTP-3 all complete text, repeated-prefix, and vision requests on stable vLLM 0.27.1.
- MTP materially improves fixed-work decode, with MTP-2 providing the best conservative balance for Hermes.
- Prefix reuse works for parent and all three MTP depths in this direct backend test.
- DFlash2 can run and is fastest in a specially qualified build, but its current agent tradeoffs are poor.

### Not proven

- No 30–60 minute heat-soak or sustained decode-degradation test was performed.
- No full 131K prompt was processed; vLLM reported capacity, but the workload did not fill the entire context.
- No concurrency scaling test was run despite a four-sequence server ceiling.
- No Hermes session, tool-call loop, compaction event, or multi-turn context-growth sequence was tested yet.
- The vision arm was a pass/fail path check, not an accuracy benchmark.
- DFlash2 is not directly comparable to stable MTP because runtime and memory cap differed.

## Decision

Use **MTP-2** for the first Hermes integration. Keep MTP-3 as the performance candidate for a later controlled heat-soak. Keep parent as the diagnostic fallback. Do not use DFlash2 as the initial Hermes server.

## Next measurements

1. Run a 60-minute fixed-work soak for parent, MTP-2, and MTP-3; fit decode against elapsed time and temperature.
2. Run context anchors (8K, 32K, 64K, 100K, and 131K) to measure decode degradation against active context—not wall time.
3. Run concurrency 1, 2, and 4 to separate per-request latency from aggregate throughput.
4. Connect Hermes and measure its true initial prefix, cache hits across turns, context growth, tool correctness, and compaction behavior.
5. Add a direct structured tool-call request before attributing any later parser failure to Hermes.

## Reproduction

Regenerate this report and all SVG charts with:

```bash
python3 scripts/analyze-smoke-campaign.py results/smoke-20260823-baseline-mtp
```

The charts and calculations use only `summary.json`, each scored arm's `client-results.jsonl`, and retained telemetry. No values are manually entered into the generator.
