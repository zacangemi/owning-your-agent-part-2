#!/usr/bin/env python3
"""Credential-safe WHOOP data boundary for local agents.

The WHOOP server client owns OAuth and raw API responses. This program exposes
one small, deterministic operation to Hermes: ``whoop.current``. It prints
health measurements and recent baselines, but never prints credentials or the
WHOOP user identifier.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from typing import Any, Iterable

import whoop_server


OPERATION = "whoop.current"


def _object(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise whoop_server.WhoopError(f"WHOOP snapshot omitted '{field}'")
    return value


def _number(value: Any, field: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise whoop_server.WhoopError(f"WHOOP snapshot omitted numeric '{field}'")
    return float(value)


def _optional_number(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _minutes(milliseconds: Any, field: str) -> float:
    return round(_number(milliseconds, field) / 60_000, 1)


def _mean(values: Iterable[float | None], digits: int = 1) -> float | None:
    clean = [value for value in values if value is not None]
    return round(statistics.fmean(clean), digits) if clean else None


def _recovery_metrics(record: dict[str, Any]) -> dict[str, float | None]:
    score = _object(record.get("score"), "latest_recovery.score")
    return {
        "recovery_score_percent": _optional_number(score.get("recovery_score")),
        "resting_heart_rate_bpm": _optional_number(score.get("resting_heart_rate")),
        "hrv_rmssd_ms": _optional_number(score.get("hrv_rmssd_milli")),
        "spo2_percent": _optional_number(score.get("spo2_percentage")),
        "skin_temperature_c": _optional_number(score.get("skin_temp_celsius")),
    }


def _sleep_metrics(record: dict[str, Any]) -> dict[str, float | int | str | None]:
    score = _object(record.get("score"), "matching_sleep.score")
    stages = _object(score.get("stage_summary"), "matching_sleep.score.stage_summary")
    need = _object(score.get("sleep_needed"), "matching_sleep.score.sleep_needed")

    light_ms = _number(stages.get("total_light_sleep_time_milli"), "light sleep")
    deep_ms = _number(stages.get("total_slow_wave_sleep_time_milli"), "deep sleep")
    rem_ms = _number(stages.get("total_rem_sleep_time_milli"), "REM sleep")
    total_sleep_ms = light_ms + deep_ms + rem_ms
    total_need_ms = sum(
        _number(need.get(key), key)
        for key in (
            "baseline_milli",
            "need_from_sleep_debt_milli",
            "need_from_recent_strain_milli",
            "need_from_recent_nap_milli",
        )
    )

    return {
        "start": record.get("start") if isinstance(record.get("start"), str) else None,
        "end": record.get("end") if isinstance(record.get("end"), str) else None,
        "timezone_offset": (
            record.get("timezone_offset")
            if isinstance(record.get("timezone_offset"), str)
            else None
        ),
        "time_in_bed_minutes": _minutes(stages.get("total_in_bed_time_milli"), "time in bed"),
        "time_asleep_minutes": round(total_sleep_ms / 60_000, 1),
        "awake_minutes": _minutes(stages.get("total_awake_time_milli"), "awake time"),
        "light_sleep_minutes": round(light_ms / 60_000, 1),
        "deep_sleep_minutes": round(deep_ms / 60_000, 1),
        "rem_sleep_minutes": round(rem_ms / 60_000, 1),
        "sleep_need_minutes": round(total_need_ms / 60_000, 1),
        "sleep_debt_minutes": _minutes(need.get("need_from_sleep_debt_milli"), "sleep debt"),
        "sleep_performance_percent": _optional_number(score.get("sleep_performance_percentage")),
        "sleep_consistency_percent": _optional_number(score.get("sleep_consistency_percentage")),
        "sleep_efficiency_percent": _optional_number(score.get("sleep_efficiency_percentage")),
        "respiratory_rate_bpm": _optional_number(score.get("respiratory_rate")),
        "disturbance_count": int(_number(stages.get("disturbance_count"), "disturbances")),
        "sleep_cycle_count": int(_number(stages.get("sleep_cycle_count"), "sleep cycles")),
    }


def _baseline_recovery(records: list[dict[str, Any]], current_cycle: Any) -> dict[str, float | None]:
    previous = [
        _recovery_metrics(record)
        for record in records
        if record.get("cycle_id") != current_cycle and isinstance(record.get("score"), dict)
    ]
    keys = (
        "recovery_score_percent",
        "resting_heart_rate_bpm",
        "hrv_rmssd_ms",
        "spo2_percent",
        "skin_temperature_c",
    )
    return {key: _mean([record.get(key) for record in previous], 2) for key in keys}


def _baseline_sleep(records: list[dict[str, Any]], current_sleep_id: Any) -> dict[str, float | None]:
    previous = [
        _sleep_metrics(record)
        for record in records
        if record.get("id") != current_sleep_id and isinstance(record.get("score"), dict)
    ]
    keys = (
        "time_asleep_minutes",
        "sleep_performance_percent",
        "sleep_consistency_percent",
        "sleep_efficiency_percent",
        "respiratory_rate_bpm",
    )
    return {key: _mean([record.get(key) for record in previous], 2) for key in keys}


def build_current_payload(snapshot: dict[str, Any]) -> dict[str, Any]:
    recovery = _object(snapshot.get("latest_recovery"), "latest_recovery")
    sleep = _object(snapshot.get("matching_sleep"), "matching_sleep")
    history = _object(snapshot.get("history"), "history")
    recovery_history = history.get("recoveries")
    sleep_history = history.get("primary_sleeps")
    if not isinstance(recovery_history, list) or not isinstance(sleep_history, list):
        raise whoop_server.WhoopError("WHOOP snapshot history is incomplete")

    fetched_at = snapshot.get("fetched_at")
    if not isinstance(fetched_at, str):
        raise whoop_server.WhoopError("WHOOP snapshot omitted fetched_at")

    return {
        "schema_version": 1,
        "operation": OPERATION,
        "source": "WHOOP Developer API v2",
        "source_fetched_at": fetched_at,
        "score_state": recovery.get("score_state"),
        "recovery": _recovery_metrics(recovery),
        "sleep": _sleep_metrics(sleep),
        "recent_baseline_excluding_current": {
            "recovery": _baseline_recovery(
                [record for record in recovery_history if isinstance(record, dict)],
                recovery.get("cycle_id"),
            ),
            "sleep": _baseline_sleep(
                [record for record in sleep_history if isinstance(record, dict)],
                sleep.get("id"),
            ),
        },
        "interpretation_guardrails": [
            "Informational wellness summary only; not medical advice or diagnosis.",
            "Treat missing values as unknown and never invent measurements.",
            "Compare the current record with the supplied recent baseline, not population norms.",
        ],
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Local WHOOP boundary for Hermes")
    parser.add_argument("command", choices=["current"])
    return parser


def main(argv: list[str] | None = None) -> int:
    _build_parser().parse_args(argv)
    try:
        snapshot = whoop_server._client_from_defaults().sync()
        print(json.dumps(build_current_payload(snapshot), indent=2, sort_keys=True))
    except whoop_server.WhoopError as exc:
        print(json.dumps({"operation": OPERATION, "error": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
