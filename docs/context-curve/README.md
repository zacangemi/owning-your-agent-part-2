# Qwen3.8 decode degradation through the full 131K context

The campaign completed all 144 measured requests: four cold server arms, 12 exact context anchors per arm, and three fixed 256-token outputs per anchor. The final request in every arm contained 130,816 prompt tokens and generated 256 tokens, landing exactly at the 131,072-token server ceiling.

![All four decode curves](charts/01-full-context-decode.svg)

## Endpoint result

| Arm | Near-empty decode | Full-context decode | Endpoint loss | Full-context uplift vs parent |
|---|---:|---:|---:|---:|
| Parent | 48.27 t/s | 42.94 t/s | 11.05% | +0.00% |
| MTP-1 | 58.41 t/s | 56.84 t/s | 2.69% | +32.38% |
| MTP-2 | 69.92 t/s | 56.57 t/s | 19.09% | +31.76% |
| MTP-3 | 67.47 t/s | 57.76 t/s | 14.40% | +34.51% |

The parent model provides the cleanest measurement of context cost: it declined from 48.27 to 42.94 t/s, an 11.05% loss. A simple line fit across the 12 parent anchors has R²=0.9952 and a slope of -5.19 t/s per complete context window.

![Normalized retained decode](charts/02-normalized-decode-loss.svg)

The MTP curves are real deployment curves, not pure attention-cost curves. They combine the growing context cost with changing speculative acceptance. As a result, a deeper point can occasionally run faster than a shallower one when the MTP head predicts that generated sequence more successfully.

![MTP accepted drafts per round](charts/03-mtp-acceptance-by-context.svg)

## Complete median decode table

| Terminal context | Prompt tokens | Parent | MTP-1 | MTP-2 | MTP-3 |
|---:|---:|---:|---:|---:|---:|
| 0.6% | 512 | 48.27 t/s | 58.41 t/s | 69.92 t/s | 67.47 t/s |
| 6.4% | 8,192 | 47.77 t/s | 59.35 t/s | 69.57 t/s | 70.91 t/s |
| 12.7% | 16,384 | 47.29 t/s | 60.39 t/s | 68.10 t/s | 71.26 t/s |
| 25.2% | 32,768 | 46.56 t/s | 58.57 t/s | 68.91 t/s | 69.92 t/s |
| 37.7% | 49,152 | 45.85 t/s | 56.86 t/s | 63.69 t/s | 64.81 t/s |
| 50.2% | 65,536 | 45.29 t/s | 56.60 t/s | 63.52 t/s | 64.75 t/s |
| 62.7% | 81,920 | 44.66 t/s | 57.86 t/s | 58.84 t/s | 64.16 t/s |
| 75.2% | 98,304 | 44.11 t/s | 54.37 t/s | 61.65 t/s | 62.41 t/s |
| 87.7% | 114,688 | 43.51 t/s | 54.53 t/s | 58.06 t/s | 64.26 t/s |
| 93.9% | 122,880 | 43.17 t/s | 54.44 t/s | 60.30 t/s | 59.55 t/s |
| 97.1% | 126,976 | 42.99 t/s | 55.33 t/s | 56.10 t/s | 55.27 t/s |
| 100.0% | 130,816 | 42.94 t/s | 56.84 t/s | 56.57 t/s | 57.76 t/s |

## Method

- Model: official Qwen3.8-27B-FP8.
- Runtime: stable vLLM 0.27.1 on two RTX 3090 Founders Edition cards with TP=2.
- Server context: 131,072 tokens; FP8 E4M3 KV; prefix caching and chunked prefill enabled; 0.92 GPU-memory utilization.
- Speculation: parent-only, native MTP-1, native MTP-2, and native MTP-3.
- Sampling: checkpoint defaults—temperature 1.0, top-k 20, top-p 0.95—with a fixed seed.
- Workload: one deterministic synthetic chat template, exact server-counted prompt anchors, and three forced 256-token outputs at each anchor.
- Repetitions two and three reused the identical cached prefix. Decode timing begins with the first streamed model token, so prefill is excluded from the output-rate calculation.

## Architecture interpretation

Qwen3.8-27B contains 64 text layers: 48 linear-attention layers and 16 full-attention layers, with full attention every fourth layer. Therefore the curve should not be described as every attention head scanning the entire history on every layer. The parent slowdown reflects the complete hybrid decode path: the growing full-attention KV reads, hybrid recurrent/cache state, kernels, scheduling, and memory traffic.

## Thermal and fit checks

| Arm | Peak temperature | Peak power | Peak VRAM/GPU | Software thermal samples |
|---|---:|---:|---:|---:|
| Parent | 63°C | 349.6 W | 22407 MiB | 0 |
| MTP-1 | 63°C | 349.2 W | 23471 MiB | 0 |
| MTP-2 | 64°C | 349.0 W | 23503 MiB | 0 |
| MTP-3 | 64°C | 349.3 W | 23487 MiB | 1 |

## Caveats

- This is a controlled synthetic length study, not a quality benchmark and not yet a Hermes transcript.
- MTP acceptance is workload-dependent. Another prompt or generated sequence can change the MTP curves while leaving the parent context-cost trend broadly similar.
- The chart uses the median of three client-observed decode rates. It is not aggregate serving throughput.
- At the full-context point, the first cold-prefix MTP-1 and MTP-2 requests decoded more slowly than their two warm-prefix repetitions. The median protects the plotted result, but the observation is retained and its cause is not asserted.
- The charts preserve the 85% planning marker used when this context campaign
  was generated. The final corrected Hermes campaign used an 80% compaction
  threshold; this study intentionally continued to 100%.
