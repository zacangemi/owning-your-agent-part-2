from __future__ import annotations

import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
import unittest
from unittest import mock
import urllib.error
import urllib.parse


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import whoop_server  # noqa: E402


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self) -> bytes:
        return self.payload


class WhoopServerClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        root = Path(self.temporary_directory.name)
        self.client_path = root / "config" / "whoop_client.json"
        self.token_path = root / "data" / "whoop_tokens.json"
        self.snapshot_path = root / "data" / "whoop_snapshot.json"
        self.client = whoop_server.WhoopServerClient(
            self.client_path,
            self.token_path,
            self.snapshot_path,
        )

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def configure(self) -> None:
        self.client.configure("client-id", "client-secret", "refresh-old")

    def install_current_access_token(self) -> None:
        self.configure()
        whoop_server._atomic_write_json(
            self.token_path,
            {
                "access_token": "access-current",
                "refresh_token": "refresh-current",
                "expires_at_epoch": time.time() + 3_600,
            },
        )

    def test_configure_writes_private_files_outside_repository(self) -> None:
        self.configure()

        self.assertEqual(stat.S_IMODE(self.client_path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.token_path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.client_path.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.token_path.parent.stat().st_mode), 0o700)
        self.assertEqual(
            json.loads(self.token_path.read_text(encoding="utf-8"))["refresh_token"],
            "refresh-old",
        )

    def test_current_access_token_does_not_rotate(self) -> None:
        self.install_current_access_token()

        with mock.patch("whoop_server.urllib.request.urlopen") as urlopen:
            result = self.client.access_token()

        self.assertEqual(result, "access-current")
        urlopen.assert_not_called()

    def test_refresh_uses_official_form_and_atomically_saves_replacements(self) -> None:
        self.configure()

        def fake_urlopen(request, timeout):
            self.assertEqual(request.full_url, whoop_server.TOKEN_URL)
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(timeout, whoop_server.HTTP_TIMEOUT_SECONDS)
            form = urllib.parse.parse_qs(request.data.decode("utf-8"))
            self.assertEqual(form["grant_type"], ["refresh_token"])
            self.assertEqual(form["refresh_token"], ["refresh-old"])
            self.assertEqual(form["client_id"], ["client-id"])
            self.assertEqual(form["client_secret"], ["client-secret"])
            self.assertEqual(form["scope"], ["offline"])
            return FakeResponse(
                {
                    "access_token": "access-new",
                    "refresh_token": "refresh-new",
                    "expires_in": 3600,
                    "token_type": "bearer",
                    "scope": "offline read:recovery read:sleep",
                }
            )

        with mock.patch(
            "whoop_server.urllib.request.urlopen", side_effect=fake_urlopen
        ):
            result = self.client.access_token(force_refresh=True)

        stored = json.loads(self.token_path.read_text(encoding="utf-8"))
        self.assertEqual(result, "access-new")
        self.assertEqual(stored["access_token"], "access-new")
        self.assertEqual(stored["refresh_token"], "refresh-new")
        self.assertGreater(stored["expires_at_epoch"], time.time() + 3_500)
        self.assertEqual(stat.S_IMODE(self.token_path.stat().st_mode), 0o600)

    def test_failed_refresh_leaves_original_token_file_unchanged(self) -> None:
        self.configure()
        original = self.token_path.read_bytes()
        error = urllib.error.HTTPError(
            whoop_server.TOKEN_URL,
            400,
            "Bad Request",
            {},
            io.BytesIO(b'{"error":"invalid_grant"}'),
        )

        with mock.patch(
            "whoop_server.urllib.request.urlopen", side_effect=error
        ), self.assertRaisesRegex(whoop_server.WhoopError, "invalid_grant"):
            self.client.access_token(force_refresh=True)

        self.assertEqual(self.token_path.read_bytes(), original)

    def test_unauthorized_api_request_refreshes_and_retries_once(self) -> None:
        self.install_current_access_token()
        api_attempts = 0
        refresh_attempts = 0

        def fake_urlopen(request, timeout):
            nonlocal api_attempts, refresh_attempts
            del timeout
            if request.full_url == whoop_server.TOKEN_URL:
                refresh_attempts += 1
                return FakeResponse(
                    {
                        "access_token": "access-replacement",
                        "refresh_token": "refresh-replacement",
                        "expires_in": 3600,
                        "token_type": "bearer",
                        "scope": "offline read:recovery",
                    }
                )

            api_attempts += 1
            if api_attempts == 1:
                self.assertEqual(
                    request.get_header("Authorization"), "Bearer access-current"
                )
                raise urllib.error.HTTPError(
                    request.full_url,
                    401,
                    "Unauthorized",
                    {},
                    io.BytesIO(b'{"error":"invalid_token"}'),
                )

            self.assertEqual(
                request.get_header("Authorization"), "Bearer access-replacement"
            )
            return FakeResponse({"records": [{"ok": True}]})

        with mock.patch(
            "whoop_server.urllib.request.urlopen", side_effect=fake_urlopen
        ):
            result = self.client.get_json("/recovery", {"limit": 1})

        stored = json.loads(self.token_path.read_text(encoding="utf-8"))
        self.assertEqual(result, {"records": [{"ok": True}]})
        self.assertEqual(api_attempts, 2)
        self.assertEqual(refresh_attempts, 1)
        self.assertEqual(stored["access_token"], "access-replacement")
        self.assertEqual(stored["refresh_token"], "refresh-replacement")

    def test_second_unauthorized_response_is_not_retried_forever(self) -> None:
        self.install_current_access_token()
        api_attempts = 0
        refresh_attempts = 0

        def fake_urlopen(request, timeout):
            nonlocal api_attempts, refresh_attempts
            del timeout
            if request.full_url == whoop_server.TOKEN_URL:
                refresh_attempts += 1
                return FakeResponse(
                    {
                        "access_token": "access-replacement",
                        "refresh_token": "refresh-replacement",
                        "expires_in": 3600,
                    }
                )

            api_attempts += 1
            raise urllib.error.HTTPError(
                request.full_url,
                401,
                "Unauthorized",
                {},
                io.BytesIO(b'{"error":"invalid_token"}'),
            )

        with mock.patch(
            "whoop_server.urllib.request.urlopen", side_effect=fake_urlopen
        ), self.assertRaises(whoop_server.WhoopHTTPError) as raised:
            self.client.get_json("/recovery", {"limit": 1})

        self.assertEqual(raised.exception.status_code, 401)
        self.assertEqual(api_attempts, 2)
        self.assertEqual(refresh_attempts, 1)

    def test_non_unauthorized_api_error_is_not_refreshed(self) -> None:
        self.install_current_access_token()
        original = self.token_path.read_bytes()
        attempts = 0

        def fake_urlopen(request, timeout):
            nonlocal attempts
            del timeout
            attempts += 1
            raise urllib.error.HTTPError(
                request.full_url,
                500,
                "Server Error",
                {},
                io.BytesIO(b'{"error":"server_error"}'),
            )

        with mock.patch(
            "whoop_server.urllib.request.urlopen", side_effect=fake_urlopen
        ), self.assertRaises(whoop_server.WhoopHTTPError) as raised:
            self.client.get_json("/recovery", {"limit": 1})

        self.assertEqual(raised.exception.status_code, 500)
        self.assertEqual(attempts, 1)
        self.assertEqual(self.token_path.read_bytes(), original)

    def test_unauthorized_request_reuses_token_rotated_by_another_process(self) -> None:
        self.install_current_access_token()
        api_attempts = 0

        def fake_urlopen(request, timeout):
            nonlocal api_attempts
            del timeout
            self.assertNotEqual(request.full_url, whoop_server.TOKEN_URL)
            api_attempts += 1
            if api_attempts == 1:
                whoop_server._atomic_write_json(
                    self.token_path,
                    {
                        "access_token": "test-other",
                        "refresh_token": "refresh-other",
                        "expires_at_epoch": time.time() + 3600,
                    },
                )
                raise urllib.error.HTTPError(
                    request.full_url,
                    401,
                    "Unauthorized",
                    {},
                    io.BytesIO(b'{"error":"invalid_token"}'),
                )

            self.assertEqual(
                request.get_header("Authorization"),
                    "Bearer test-other",
            )
            return FakeResponse({"records": []})

        with mock.patch(
            "whoop_server.urllib.request.urlopen", side_effect=fake_urlopen
        ):
            result = self.client.get_json("/recovery", {"limit": 1})

        self.assertEqual(result, {"records": []})
        self.assertEqual(api_attempts, 2)

    def test_sync_uses_recovery_sleep_id_and_separates_naps(self) -> None:
        self.install_current_access_token()
        sleep_id = "00000000-0000-4000-8000-000000000001"
        calls: list[str] = []

        def fake_urlopen(request, timeout):
            del timeout
            calls.append(request.full_url)
            self.assertEqual(request.get_header("Authorization"), "Bearer access-current")
            if "/recovery?" in request.full_url:
                return FakeResponse(
                    {
                        "records": [
                            {
                                "sleep_id": sleep_id,
                                "score_state": "SCORED",
                                "score": {"recovery_score": 56},
                            }
                        ]
                    }
                )
            if request.full_url.endswith(f"/activity/sleep/{sleep_id}"):
                return FakeResponse(
                    {
                        "id": sleep_id,
                        "nap": False,
                        "score_state": "SCORED",
                        "score": {"sleep_performance_percentage": 82},
                    }
                )
            if "/activity/sleep?" in request.full_url:
                return FakeResponse(
                    {
                        "records": [
                            {
                                "id": sleep_id,
                                "nap": False,
                                "score_state": "SCORED",
                                "score": {"sleep_performance_percentage": 82},
                            },
                            {
                                "id": "00000000-0000-4000-8000-000000000003",
                                "nap": True,
                                "score_state": "SCORED",
                                "score": {"sleep_performance_percentage": 27},
                            },
                        ]
                    }
                )
            self.fail(f"Unexpected URL: {request.full_url}")

        with mock.patch(
            "whoop_server.urllib.request.urlopen", side_effect=fake_urlopen
        ):
            snapshot = self.client.sync()

        self.assertTrue(any(url.endswith(f"/activity/sleep/{sleep_id}") for url in calls))
        self.assertEqual(snapshot["matching_sleep"]["id"], sleep_id)
        self.assertEqual(len(snapshot["history"]["primary_sleeps"]), 1)
        self.assertEqual(len(snapshot["history"]["naps"]), 1)
        self.assertEqual(stat.S_IMODE(self.snapshot_path.stat().st_mode), 0o600)

    def test_private_reader_rejects_group_readable_secret_file(self) -> None:
        self.configure()
        os.chmod(self.token_path, 0o640)

        with self.assertRaisesRegex(whoop_server.WhoopError, "expected 600"):
            self.client.access_token()

    def test_safe_status_never_returns_secret_values(self) -> None:
        self.install_current_access_token()

        serialized = json.dumps(self.client.safe_status())

        self.assertNotIn("client-secret", serialized)
        self.assertNotIn("access-current", serialized)
        self.assertNotIn("refresh-current", serialized)
        self.assertIn("refresh_token_present", serialized)


if __name__ == "__main__":
    unittest.main()
