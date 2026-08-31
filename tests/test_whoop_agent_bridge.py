from __future__ import annotations

from pathlib import Path
import sys
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import whoop_agent_bridge  # noqa: E402
import whoop_server  # noqa: E402


def sleep_record(identifier: str, cycle_id: int, *, minutes: int, performance: int) -> dict:
    return {
        "id": identifier,
        "cycle_id": cycle_id,
        "start": "2026-08-29T04:00:00Z",
        "end": "2026-08-29T12:00:00Z",
        "timezone_offset": "-04:00",
        "score_state": "SCORED",
        "score": {
            "stage_summary": {
                "total_in_bed_time_milli": (minutes + 30) * 60_000,
                "total_awake_time_milli": 30 * 60_000,
                "total_light_sleep_time_milli": (minutes - 180) * 60_000,
                "total_slow_wave_sleep_time_milli": 90 * 60_000,
                "total_rem_sleep_time_milli": 90 * 60_000,
                "disturbance_count": 5,
                "sleep_cycle_count": 4,
            },
            "sleep_needed": {
                "baseline_milli": 450 * 60_000,
                "need_from_sleep_debt_milli": 30 * 60_000,
                "need_from_recent_strain_milli": 5 * 60_000,
                "need_from_recent_nap_milli": 0,
            },
            "sleep_performance_percentage": performance,
            "sleep_consistency_percentage": 75,
            "sleep_efficiency_percentage": 94,
            "respiratory_rate": 17.2,
        },
    }


def recovery_record(cycle_id: int, sleep_id: str, score: int, hrv: int) -> dict:
    return {
        "cycle_id": cycle_id,
        "sleep_id": sleep_id,
        "score_state": "SCORED",
        "score": {
            "recovery_score": score,
            "resting_heart_rate": 60,
            "hrv_rmssd_milli": hrv,
            "spo2_percentage": 94,
            "skin_temp_celsius": 34.2,
        },
    }


class WhoopAgentBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.current_sleep = sleep_record("sleep-current", 2, minutes=420, performance=82)
        self.previous_sleep = sleep_record("sleep-previous", 1, minutes=360, performance=70)
        self.current_recovery = recovery_record(2, "sleep-current", 56, 68)
        self.previous_recovery = recovery_record(1, "sleep-previous", 44, 50)
        self.snapshot = {
            "fetched_at": "2026-08-29T12:00:00Z",
            "latest_recovery": self.current_recovery,
            "matching_sleep": self.current_sleep,
            "history": {
                "recoveries": [self.current_recovery, self.previous_recovery],
                "primary_sleeps": [self.current_sleep, self.previous_sleep],
                "naps": [],
            },
        }

    def test_builds_compact_agent_contract_with_units_and_baselines(self) -> None:
        payload = whoop_agent_bridge.build_current_payload(self.snapshot)

        self.assertEqual(payload["operation"], "whoop.current")
        self.assertEqual(payload["recovery"]["recovery_score_percent"], 56.0)
        self.assertEqual(payload["sleep"]["time_asleep_minutes"], 420.0)
        self.assertEqual(payload["sleep"]["sleep_need_minutes"], 485.0)
        self.assertEqual(
            payload["recent_baseline_excluding_current"]["recovery"]["hrv_rmssd_ms"],
            50.0,
        )
        self.assertEqual(
            payload["recent_baseline_excluding_current"]["sleep"]["time_asleep_minutes"],
            360.0,
        )

    def test_never_exposes_user_or_oauth_fields(self) -> None:
        self.current_recovery.update({"user_id": 123, "access_token": "secret"})
        self.current_sleep.update({"user_id": 123, "refresh_token": "secret"})

        rendered = str(whoop_agent_bridge.build_current_payload(self.snapshot))

        self.assertNotIn("user_id", rendered)
        self.assertNotIn("access_token", rendered)
        self.assertNotIn("refresh_token", rendered)
        self.assertNotIn("secret", rendered)

    def test_rejects_incomplete_snapshot(self) -> None:
        with self.assertRaises(whoop_server.WhoopError):
            whoop_agent_bridge.build_current_payload({"fetched_at": "now"})


if __name__ == "__main__":
    unittest.main()
