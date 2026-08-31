#!/usr/bin/env bash

# Owning Your Agent, Part 2
# Conservative dual-RTX-3090 baseline for official Qwen3.8-27B-FP8.
# Vision is retained. MTP is opt-in through VLLM_MTP_TOKENS=1, 2, or 3.

set -Eeuo pipefail

readonly DEFAULT_MODEL_PATH="${HOME}/models/Qwen3.8-27B-FP8"
readonly DEFAULT_VLLM_BIN="$(command -v vllm || true)"
readonly DEFAULT_DFLASH_MODEL_PATH="${HOME}/models/Qwen3.8-27B-DFlash2"
readonly DEFAULT_DFLASH_VLLM_BIN="${VLLM_DFLASH_BIN:-${DEFAULT_VLLM_BIN}}"

MODEL_PATH="${QWEN_MODEL_PATH:-${DEFAULT_MODEL_PATH}}"
VLLM_BIN="${VLLM_BIN:-}"
SERVED_MODEL_NAME="${VLLM_SERVED_MODEL_NAME:-qwen3.8-27b-fp8}"
SERVER_HOST="${VLLM_HOST:-localhost}"
SERVER_PORT="${VLLM_PORT:-8000}"
GPU_MEMORY_UTILIZATION="${VLLM_GPU_MEMORY_UTILIZATION:-}"
MAX_MODEL_LEN="${VLLM_MAX_MODEL_LEN:-131072}"
MAX_NUM_BATCHED_TOKENS="${VLLM_MAX_NUM_BATCHED_TOKENS:-8192}"
MAX_NUM_SEQS="${VLLM_MAX_NUM_SEQS:-4}"
MTP_TOKENS="${VLLM_MTP_TOKENS:-0}"
SPECULATIVE_METHOD="${VLLM_SPECULATIVE_METHOD:-}"
DFLASH_MODEL_PATH="${VLLM_DFLASH_MODEL_PATH:-${DEFAULT_DFLASH_MODEL_PATH}}"
DFLASH_TOKENS="${VLLM_DFLASH_TOKENS:-7}"

if [[ -z "${SPECULATIVE_METHOD}" ]]; then
  if (( MTP_TOKENS > 0 )); then
    SPECULATIVE_METHOD="mtp"
  else
    SPECULATIVE_METHOD="parent"
  fi
fi

if [[ -z "${VLLM_BIN}" ]]; then
  if [[ "${SPECULATIVE_METHOD}" == "dflash" ]]; then
    VLLM_BIN="${DEFAULT_DFLASH_VLLM_BIN}"
  else
    VLLM_BIN="${DEFAULT_VLLM_BIN}"
  fi
fi

if [[ -z "${GPU_MEMORY_UTILIZATION}" ]]; then
  if [[ "${SPECULATIVE_METHOD}" == "dflash" ]]; then
    GPU_MEMORY_UTILIZATION="0.96"
  else
    GPU_MEMORY_UTILIZATION="0.92"
  fi
fi

export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0,1}"
export TOKENIZERS_PARALLELISM="${TOKENIZERS_PARALLELISM:-false}"

if [[ ! -x "${VLLM_BIN}" ]]; then
  echo "ERROR: vLLM executable not found or not executable: ${VLLM_BIN}" >&2
  exit 1
fi

if [[ ! -d "${MODEL_PATH}" ]]; then
  echo "ERROR: model directory does not exist: ${MODEL_PATH}" >&2
  exit 1
fi

for required_file in config.json generation_config.json model.safetensors.index.json; do
  if [[ ! -f "${MODEL_PATH}/${required_file}" ]]; then
    echo "ERROR: model directory is missing ${required_file}" >&2
    exit 1
  fi
done

if [[ "${CUDA_VISIBLE_DEVICES}" != *,* ]]; then
  echo "ERROR: this TP=2 baseline requires two comma-separated CUDA devices." >&2
  echo "Current CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES}" >&2
  exit 1
fi

if [[ ! "${MTP_TOKENS}" =~ ^[0-3]$ ]]; then
  echo "ERROR: VLLM_MTP_TOKENS must be 0, 1, 2, or 3; got ${MTP_TOKENS}." >&2
  exit 1
fi

if [[ ! "${SPECULATIVE_METHOD}" =~ ^(parent|mtp|dflash)$ ]]; then
  echo "ERROR: VLLM_SPECULATIVE_METHOD must be parent, mtp, or dflash." >&2
  exit 1
fi

if [[ "${SPECULATIVE_METHOD}" == "dflash" && ! -f "${DFLASH_MODEL_PATH}/model.safetensors" ]]; then
  echo "ERROR: DFlash2 draft checkpoint not found: ${DFLASH_MODEL_PATH}" >&2
  exit 1
fi

VLLM_ARGS=(
  serve "${MODEL_PATH}"

  # Local OpenAI-compatible endpoint for Hermes on this same machine.
  --host "${SERVER_HOST}"
  --port "${SERVER_PORT}"
  --served-model-name "${SERVED_MODEL_NAME}"

  # Split the dense FP8 checkpoint across both RTX 3090s.
  --tensor-parallel-size 2
  --gpu-memory-utilization "${GPU_MEMORY_UTILIZATION}"

  # Long-agent baseline. The checkpoint declares a 262,144-token native limit.
  --max-model-len "${MAX_MODEL_LEN}"
  --kv-cache-dtype fp8_e4m3
  --enable-prefix-caching

  # Balanced agent scheduling. These are baseline choices to measure and tune.
  --enable-chunked-prefill
  --max-num-batched-tokens "${MAX_NUM_BATCHED_TOKENS}"
  --max-num-seqs "${MAX_NUM_SEQS}"
  --scheduling-policy fcfs

  # Retain vision. "weights" is vLLM's conservative TP encoder mode.
  # No manual --limit-mm-per-prompt cap is imposed.
  --mm-encoder-tp-mode weights

  # Parse Qwen reasoning and tool calls for an OpenAI-compatible client.
  --reasoning-parser qwen3
  --enable-auto-tool-choice
  --tool-call-parser qwen3_coder

  # Use the checkpoint's current official thinking-mode sampler.
  --generation-config auto
)

# The official checkpoint includes mtp.safetensors, but vLLM does not activate
# it unless speculative decoding is requested explicitly.
if [[ "${SPECULATIVE_METHOD}" == "mtp" ]] && (( MTP_TOKENS > 0 )); then
  VLLM_ARGS+=(--speculative-config "{\"method\":\"mtp\",\"num_speculative_tokens\":${MTP_TOKENS}}")
elif [[ "${SPECULATIVE_METHOD}" == "dflash" ]]; then
  VLLM_ARGS+=(--speculative-config "{\"method\":\"dflash\",\"model\":\"${DFLASH_MODEL_PATH}\",\"num_speculative_tokens\":${DFLASH_TOKENS}}")
fi

# Authentication is optional while the endpoint remains loopback-only. Inject a
# key at runtime if Hermes or a later network design requires it; never commit it.
if [[ -n "${VLLM_API_KEY:-}" ]]; then
  VLLM_ARGS+=(--api-key "${VLLM_API_KEY}")
fi

echo "Starting Owning Your Agent, Part 2 model server"
echo "  model:      ${MODEL_PATH}"
echo "  served as:  ${SERVED_MODEL_NAME}"
echo "  endpoint:   http://${SERVER_HOST}:${SERVER_PORT}/v1"
echo "  GPUs:       ${CUDA_VISIBLE_DEVICES} (TP=2)"
echo "  context:    ${MAX_MODEL_LEN}"
echo "  KV cache:   fp8_e4m3"
echo "  vision:     enabled"
if [[ "${SPECULATIVE_METHOD}" == "mtp" ]] && (( MTP_TOKENS > 0 )); then
  echo "  MTP:        enabled (${MTP_TOKENS} speculative token(s))"
elif [[ "${SPECULATIVE_METHOD}" == "dflash" ]]; then
  echo "  DFlash2:    enabled (${DFLASH_TOKENS} speculative tokens)"
  echo "  draft:      ${DFLASH_MODEL_PATH}"
else
  echo "  speculative decoding: disabled (parent baseline)"
fi

exec "${VLLM_BIN}" "${VLLM_ARGS[@]}"
