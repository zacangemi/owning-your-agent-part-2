#!/usr/bin/env python3
"""Idempotent WHOOP morning-event gate for Hermes cron.

The ``check`` command is deliberately tiny on stdout because Hermes consumes
its final line as a pre-run decision. Health measurements never cross this
boundary; the existing agent bridge remains the only health-data interface.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any
import uuid

import whoop_server


EVENT = "new_scored_primary_sleep_recovery"
STATE_SCHEMA_VERSION = 1


def _default_state_path() -> Path:
    home = Path.home()
    data_home = Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share"))
    return data_home / "brevity-intelligence" / "morning_brief_state.json"


def _validated_event(snapshot: dict[str, Any]) -> dict[str, Any]:
    recovery = snapshot.get("latest_recovery")
    sleep = snapshot.get("matching_sleep")
    if not isinstance(recovery, dict) or not isinstance(sleep, dict):
        raise whoop_server.WhoopError("WHOOP morning event is missing recovery or sleep")
    if recovery.get("score_state") != "SCORED" or sleep.get("score_state") != "SCORED":
        raise whoop_server.WhoopError("WHOOP morning event is not fully scored")
    if sleep.get("nap") is not False:
        raise whoop_server.WhoopError("WHOOP morning event is not a primary sleep")

    recovery_sleep_id = recovery.get("sleep_id")
    sleep_id = sleep.get("id")
    if not isinstance(recovery_sleep_id, str) or recovery_sleep_id != sleep_id:
        raise whoop_server.WhoopError("WHOOP recovery does not match the primary sleep")
    try:
        normalized_sleep_id = str(uuid.UUID(recovery_sleep_id))
    except (ValueError, AttributeError) as exc:
        raise whoop_server.WhoopError("WHOOP morning event has an invalid sleep ID") from exc

    cycle_id = recovery.get("cycle_id")
    if not isinstance(cycle_id, int) or isinstance(cycle_id, bool):
        raise whoop_server.WhoopError("WHOOP morning event has an invalid cycle ID")
    updated_at = recovery.get("updated_at")
    if not isinstance(updated_at, str) or not updated_at:
        updated_at = snapshot.get("fetched_at")

    return {
        "event": EVENT,
        "sleep_id": normalized_sleep_id,
        "cycle_id": cycle_id,
        "source_updated_at": updated_at,
    }


def _read_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return whoop_server._read_private_json(path)


def decision(snapshot: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    event = _validated_event(snapshot)
    if state.get("acknowledged_sleep_id") == event["sleep_id"]:
        return {"wakeAgent": False}
    return {"wakeAgent": True, "context": event}


def acknowledge(snapshot: dict[str, Any], state_path: Path) -> dict[str, Any]:
    event = _validated_event(snapshot)
    state = {
        "schema_version": STATE_SCHEMA_VERSION,
        "acknowledged_sleep_id": event["sleep_id"],
        "acknowledged_cycle_id": event["cycle_id"],
        "source_updated_at": event["source_updated_at"],
        "acknowledged_at": whoop_server._iso_utc_now(),
    }
    whoop_server._atomic_write_json(state_path, state)
    return {"acknowledged": True, "event": EVENT}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="WHOOP morning gate for Hermes cron")
    parser.add_argument(
        "command",
        nargs="?",
        default="check",
        choices=["check", "acknowledge-current", "status"],
    )
    parser.add_argument("--state-path", type=Path, default=_default_state_path())
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _build_parser().parse_args(argv)
    try:
        if arguments.command == "status":
            state = _read_state(arguments.state_path)
            print(
                json.dumps(
                    {
                        "configured": arguments.state_path.exists(),
                        "has_acknowledged_event": bool(state.get("acknowledged_sleep_id")),
                        "acknowledged_at": state.get("acknowledged_at"),
                    },
                    sort_keys=True,
                )
            )
            return 0

        snapshot = whoop_server._client_from_defaults().sync()
        if arguments.command == "acknowledge-current":
            result = acknowledge(snapshot, arguments.state_path)
        else:
            result = decision(snapshot, _read_state(arguments.state_path))
        print(json.dumps(result, separators=(",", ":"), sort_keys=True))
    except whoop_server.WhoopError as exc:
        print(json.dumps({"error": str(exc), "event": EVENT}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
