from __future__ import annotations

import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import whoop_morning_gate  # noqa: E402
import whoop_server  # noqa: E402


SLEEP_ID = "00000000-0000-4000-8000-000000000001"
NEXT_SLEEP_ID = "00000000-0000-4000-8000-000000000002"


def snapshot(sleep_id: str = SLEEP_ID) -> dict:
    return {
        "fetched_at": "2026-08-30T13:00:00Z",
        "latest_recovery": {
            "cycle_id": 123,
            "sleep_id": sleep_id,
            "updated_at": "2026-08-30T12:59:00Z",
            "score_state": "SCORED",
            "score": {"recovery_score": 55},
        },
        "matching_sleep": {
            "id": sleep_id,
            "cycle_id": 123,
            "nap": False,
            "score_state": "SCORED",
            "score": {"sleep_performance_percentage": 81},
        },
    }


class WhoopMorningGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.state_path = Path(self.temporary_directory.name) / "private" / "state.json"

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_new_scored_primary_sleep_wakes_agent_without_health_values(self) -> None:
        result = whoop_morning_gate.decision(snapshot(), {})

        self.assertTrue(result["wakeAgent"])
        self.assertEqual(result["context"]["sleep_id"], SLEEP_ID)
        rendered = json.dumps(result)
        self.assertNotIn("recovery_score", rendered)
        self.assertNotIn("sleep_performance", rendered)
        self.assertNotIn("user_id", rendered)
        self.assertNotIn("token", rendered.lower())

    def test_acknowledged_sleep_skips_agent(self) -> None:
        result = whoop_morning_gate.decision(
            snapshot(), {"acknowledged_sleep_id": SLEEP_ID}
        )

        self.assertEqual(result, {"wakeAgent": False})

    def test_later_sleep_wakes_after_previous_acknowledgement(self) -> None:
        result = whoop_morning_gate.decision(
            snapshot(NEXT_SLEEP_ID), {"acknowledged_sleep_id": SLEEP_ID}
        )

        self.assertTrue(result["wakeAgent"])
        self.assertEqual(result["context"]["sleep_id"], NEXT_SLEEP_ID)

    def test_acknowledge_persists_private_state_atomically(self) -> None:
        result = whoop_morning_gate.acknowledge(snapshot(), self.state_path)
        stored = json.loads(self.state_path.read_text(encoding="utf-8"))

        self.assertTrue(result["acknowledged"])
        self.assertEqual(stored["acknowledged_sleep_id"], SLEEP_ID)
        self.assertEqual(stat.S_IMODE(self.state_path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.state_path.parent.stat().st_mode), 0o700)

    def test_rejects_nap_unscored_and_mismatched_records(self) -> None:
        nap = snapshot()
        nap["matching_sleep"]["nap"] = True
        unscored = snapshot()
        unscored["latest_recovery"]["score_state"] = "PENDING_SCORE"
        mismatch = snapshot()
        mismatch["matching_sleep"]["id"] = NEXT_SLEEP_ID

        for invalid in (nap, unscored, mismatch):
            with self.subTest(invalid=invalid), self.assertRaises(whoop_server.WhoopError):
                whoop_morning_gate.decision(invalid, {})


if __name__ == "__main__":
    unittest.main()
