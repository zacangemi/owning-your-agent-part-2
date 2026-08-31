#!/usr/bin/env python3
"""Private, server-side WHOOP client for Brevity Intelligence.

This program deliberately does not implement the browser authorization flow.
Postman is used once to authorize the owner and obtain the initial refresh
token. This client starts at that boundary and owns all later token rotation.

Secrets and health data are stored outside the repository:

    ~/.config/brevity-intelligence/whoop_client.json
    ~/.local/share/brevity-intelligence/whoop_tokens.json
    ~/.local/share/brevity-intelligence/whoop_snapshot.json

Directories are mode 0700 and files are mode 0600.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import getpass
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
from typing import Any, Iterator
import urllib.error
import urllib.parse
import urllib.request
import uuid


TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"
API_BASE_URL = "https://api.prod.whoop.com/developer/v2"
USER_AGENT = "Brevity-Intelligence/0.1 (private single-user research project)"
ACCESS_TOKEN_SAFETY_MARGIN_SECONDS = 60
HTTP_TIMEOUT_SECONDS = 30


class WhoopError(RuntimeError):
    """A safe-to-display WHOOP client error."""


class WhoopHTTPError(WhoopError):
    """A credential-safe WHOOP HTTP error with a machine-readable status."""

    def __init__(self, status_code: int, provider_code: str) -> None:
        self.status_code = status_code
        self.provider_code = provider_code
        super().__init__(f"WHOOP returned HTTP {status_code} ({provider_code})")


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso_utc_now() -> str:
    return _utc_now().isoformat().replace("+00:00", "Z")


def _default_paths() -> tuple[Path, Path, Path]:
    home = Path.home()
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
    data_home = Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share"))
    client_path = config_home / "brevity-intelligence" / "whoop_client.json"
    token_path = data_home / "brevity-intelligence" / "whoop_tokens.json"
    snapshot_path = data_home / "brevity-intelligence" / "whoop_snapshot.json"
    return client_path, token_path, snapshot_path


def _ensure_private_directory(path: Path) -> None:
    """Create or tighten a private directory and reject unsafe ownership."""
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise WhoopError(f"Private path is not a real directory: {path}")
    if info.st_uid != os.getuid():
        raise WhoopError(f"Private directory is not owned by the current user: {path}")
    os.chmod(path, 0o700)


def _assert_private_file(path: Path) -> None:
    """Reject symlinks, non-regular files, foreign owners, and loose modes."""
    try:
        info = path.lstat()
    except FileNotFoundError as exc:
        raise WhoopError(f"Required private file is missing: {path}") from exc

    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise WhoopError(f"Private path is not a regular file: {path}")
    if info.st_uid != os.getuid():
        raise WhoopError(f"Private file is not owned by the current user: {path}")
    if stat.S_IMODE(info.st_mode) != 0o600:
        raise WhoopError(
            f"Unsafe permissions on {path}; expected 600, found "
            f"{stat.S_IMODE(info.st_mode):03o}"
        )


def _atomic_write_json(path: Path, value: dict[str, Any]) -> None:
    """Write complete JSON privately, then atomically replace the old file."""
    _ensure_private_directory(path.parent)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    temporary_path = Path(temporary_name)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
        os.chmod(path, 0o600)
        directory_descriptor = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_descriptor)
        finally:
            os.close(directory_descriptor)
    finally:
        with contextlib.suppress(FileNotFoundError):
            temporary_path.unlink()


def _read_private_json(path: Path) -> dict[str, Any]:
    _assert_private_file(path)
    try:
        with path.open("r", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, json.JSONDecodeError) as exc:
        raise WhoopError(f"Could not read valid JSON from {path}") from exc
    if not isinstance(value, dict):
        raise WhoopError(f"Expected a JSON object in {path}")
    return value


def _required_string(value: dict[str, Any], key: str, source: Path) -> str:
    result = value.get(key)
    if not isinstance(result, str) or not result.strip():
        raise WhoopError(f"Missing required field '{key}' in {source}")
    return result.strip()


@contextlib.contextmanager
def _exclusive_token_lock(token_path: Path) -> Iterator[None]:
    """Ensure that only one local process can rotate a refresh token."""
    _ensure_private_directory(token_path.parent)
    lock_path = token_path.with_name(f".{token_path.name}.lock")
    flags = os.O_CREAT | os.O_RDWR
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(lock_path, flags, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def _provider_error(error: urllib.error.HTTPError) -> WhoopHTTPError:
    provider_code = "unknown_error"
    try:
        body = error.read(16_384).decode("utf-8", errors="replace")
        parsed = json.loads(body)
        if isinstance(parsed, dict):
            candidate = parsed.get("error") or parsed.get("code")
            if isinstance(candidate, str) and candidate:
                provider_code = candidate[:100]
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        pass
    return WhoopHTTPError(error.code, provider_code)


def _request_json(request: urllib.request.Request) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raise _provider_error(exc) from exc
    except urllib.error.URLError as exc:
        raise WhoopError("Could not reach WHOOP over HTTPS") from exc

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise WhoopError("WHOOP returned a response that was not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise WhoopError("WHOOP returned an unexpected JSON structure")
    return parsed


class WhoopServerClient:
    """Owns WHOOP token rotation and read-only v2 API requests."""

    def __init__(
        self,
        client_path: Path,
        token_path: Path,
        snapshot_path: Path,
    ) -> None:
        self.client_path = client_path
        self.token_path = token_path
        self.snapshot_path = snapshot_path

    def configure(self, client_id: str, client_secret: str, refresh_token: str) -> None:
        values = {
            "client_id": client_id.strip(),
            "client_secret": client_secret.strip(),
            "refresh_token": refresh_token.strip(),
        }
        for key, value in values.items():
            if not value:
                raise WhoopError(f"{key} cannot be empty")
            if "\n" in value or "\r" in value:
                raise WhoopError(f"{key} cannot contain a newline")

        _atomic_write_json(
            self.client_path,
            {
                "client_id": values["client_id"],
                "client_secret": values["client_secret"],
            },
        )
        _atomic_write_json(
            self.token_path,
            {
                "refresh_token": values["refresh_token"],
                "installed_at": _iso_utc_now(),
            },
        )

    def _load_client_credentials(self) -> tuple[str, str]:
        payload = _read_private_json(self.client_path)
        return (
            _required_string(payload, "client_id", self.client_path),
            _required_string(payload, "client_secret", self.client_path),
        )

    def _load_tokens(self) -> dict[str, Any]:
        payload = _read_private_json(self.token_path)
        _required_string(payload, "refresh_token", self.token_path)
        return payload

    @staticmethod
    def _access_token_is_current(tokens: dict[str, Any]) -> bool:
        access_token = tokens.get("access_token")
        expires_at = tokens.get("expires_at_epoch")
        return (
            isinstance(access_token, str)
            and bool(access_token)
            and isinstance(expires_at, (int, float))
            and expires_at > time.time() + ACCESS_TOKEN_SAFETY_MARGIN_SECONDS
        )

    def access_token(
        self,
        *,
        force_refresh: bool = False,
        rejected_access_token: str | None = None,
    ) -> str:
        with _exclusive_token_lock(self.token_path):
            tokens = self._load_tokens()
            if rejected_access_token is not None:
                stored_access_token = tokens.get("access_token")
                if (
                    stored_access_token != rejected_access_token
                    and self._access_token_is_current(tokens)
                ):
                    return _required_string(
                        tokens, "access_token", self.token_path
                    )
                force_refresh = True
            if not force_refresh and self._access_token_is_current(tokens):
                return _required_string(tokens, "access_token", self.token_path)

            client_id, client_secret = self._load_client_credentials()
            current_refresh_token = _required_string(
                tokens, "refresh_token", self.token_path
            )
            form = urllib.parse.urlencode(
                {
                    "grant_type": "refresh_token",
                    "refresh_token": current_refresh_token,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "scope": "offline",
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                TOKEN_URL,
                data=form,
                method="POST",
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "User-Agent": USER_AGENT,
                },
            )
            response = _request_json(request)
            access_token = _required_string(response, "access_token", self.token_path)
            replacement_refresh_token = _required_string(
                response, "refresh_token", self.token_path
            )
            expires_in = response.get("expires_in")
            if not isinstance(expires_in, (int, float)) or expires_in <= 0:
                raise WhoopError("WHOOP refresh response omitted a valid expires_in value")

            refreshed_at = _utc_now()
            replacement = {
                "access_token": access_token,
                "refresh_token": replacement_refresh_token,
                "token_type": response.get("token_type", "bearer"),
                "scope": response.get("scope", "offline"),
                "expires_in": expires_in,
                "expires_at_epoch": refreshed_at.timestamp() + expires_in,
                "refreshed_at": refreshed_at.isoformat().replace("+00:00", "Z"),
            }
            _atomic_write_json(self.token_path, replacement)
            return access_token

    def _authorized_get(self, url: str, access_token: str) -> dict[str, Any]:
        request = urllib.request.Request(
            url,
            method="GET",
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {access_token}",
                "User-Agent": USER_AGENT,
            },
        )
        return _request_json(request)

    def get_json(self, path: str, query: dict[str, Any] | None = None) -> dict[str, Any]:
        if not path.startswith("/"):
            raise WhoopError("WHOOP API path must begin with '/'")
        url = f"{API_BASE_URL}{path}"
        if query:
            url = f"{url}?{urllib.parse.urlencode(query)}"
        access_token = self.access_token()
        try:
            return self._authorized_get(url, access_token)
        except WhoopHTTPError as exc:
            if exc.status_code != 401:
                raise

        replacement_access_token = self.access_token(
            rejected_access_token=access_token
        )
        return self._authorized_get(url, replacement_access_token)

    def recoveries(self, limit: int = 7) -> list[dict[str, Any]]:
        if not 1 <= limit <= 25:
            raise WhoopError("Recovery limit must be between 1 and 25")
        payload = self.get_json("/recovery", {"limit": limit})
        records = payload.get("records")
        if not isinstance(records, list):
            raise WhoopError("WHOOP recovery response omitted the records list")
        return [record for record in records if isinstance(record, dict)]

    def sleeps(self, limit: int = 25) -> list[dict[str, Any]]:
        if not 1 <= limit <= 25:
            raise WhoopError("Sleep limit must be between 1 and 25")
        payload = self.get_json("/activity/sleep", {"limit": limit})
        records = payload.get("records")
        if not isinstance(records, list):
            raise WhoopError("WHOOP sleep response omitted the records list")
        return [record for record in records if isinstance(record, dict)]

    def sleep_by_id(self, sleep_id: str) -> dict[str, Any]:
        try:
            normalized_id = str(uuid.UUID(sleep_id))
        except (ValueError, AttributeError) as exc:
            raise WhoopError("Recovery contained an invalid sleep_id") from exc
        return self.get_json(f"/activity/sleep/{normalized_id}")

    def sync(self) -> dict[str, Any]:
        recoveries = self.recoveries(limit=7)
        scored_recoveries = [
            record
            for record in recoveries
            if record.get("score_state") == "SCORED"
            and isinstance(record.get("score"), dict)
            and isinstance(record.get("sleep_id"), str)
        ]
        if not scored_recoveries:
            raise WhoopError("WHOOP has not returned a scored recovery yet")

        latest_recovery = scored_recoveries[0]
        matching_sleep = self.sleep_by_id(latest_recovery["sleep_id"])
        recent_sleeps = self.sleeps(limit=25)
        scored_primary_sleeps = [
            record
            for record in recent_sleeps
            if record.get("nap") is False
            and record.get("score_state") == "SCORED"
            and isinstance(record.get("score"), dict)
        ]
        scored_naps = [
            record
            for record in recent_sleeps
            if record.get("nap") is True
            and record.get("score_state") == "SCORED"
            and isinstance(record.get("score"), dict)
        ]

        snapshot = {
            "schema_version": 1,
            "fetched_at": _iso_utc_now(),
            "latest_recovery": latest_recovery,
            "matching_sleep": matching_sleep,
            "history": {
                "recoveries": scored_recoveries,
                "primary_sleeps": scored_primary_sleeps,
                "naps": scored_naps,
            },
            "source_counts": {
                "recovery_records": len(recoveries),
                "sleep_records": len(recent_sleeps),
                "scored_recoveries": len(scored_recoveries),
                "scored_primary_sleeps": len(scored_primary_sleeps),
                "scored_naps": len(scored_naps),
            },
        }
        _atomic_write_json(self.snapshot_path, snapshot)
        return snapshot

    def safe_status(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "client_configured": self.client_path.exists(),
            "token_store_present": self.token_path.exists(),
            "snapshot_present": self.snapshot_path.exists(),
            "access_token_present": False,
            "refresh_token_present": False,
            "access_token_current": False,
        }
        if self.token_path.exists():
            tokens = self._load_tokens()
            result["access_token_present"] = bool(tokens.get("access_token"))
            result["refresh_token_present"] = bool(tokens.get("refresh_token"))
            result["access_token_current"] = self._access_token_is_current(tokens)
            expires_at = tokens.get("expires_at_epoch")
            if isinstance(expires_at, (int, float)):
                result["access_token_expires_at"] = dt.datetime.fromtimestamp(
                    expires_at, tz=dt.timezone.utc
                ).isoformat().replace("+00:00", "Z")
        if self.snapshot_path.exists():
            snapshot = _read_private_json(self.snapshot_path)
            fetched_at = snapshot.get("fetched_at")
            if isinstance(fetched_at, str):
                result["snapshot_fetched_at"] = fetched_at
        return result


def _client_from_defaults() -> WhoopServerClient:
    return WhoopServerClient(*_default_paths())


def _configure_interactively(client: WhoopServerClient) -> None:
    print("Brevity Intelligence — private WHOOP server configuration")
    print("Values are written outside the repository with owner-only permissions.")
    client_id = input("WHOOP Client ID: ").strip()
    client_secret = getpass.getpass("WHOOP Client Secret (hidden): ").strip()
    refresh_token = getpass.getpass("WHOOP Refresh Token (hidden): ").strip()
    client.configure(client_id, client_secret, refresh_token)
    print("Configuration saved. No token values were printed.")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Private WHOOP data client for Brevity Intelligence"
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser(
        "configure", help="Securely install Client ID, Client Secret, and refresh token"
    )
    subcommands.add_parser("status", help="Show safe connection metadata only")
    subcommands.add_parser("refresh", help="Rotate WHOOP tokens now")
    subcommands.add_parser(
        "sync", help="Refresh as needed and save a private WHOOP snapshot"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _build_parser().parse_args(argv)
    client = _client_from_defaults()
    try:
        if arguments.command == "configure":
            _configure_interactively(client)
        elif arguments.command == "status":
            print(json.dumps(client.safe_status(), indent=2, sort_keys=True))
        elif arguments.command == "refresh":
            client.access_token(force_refresh=True)
            print("WHOOP token rotation succeeded. No token values were printed.")
        elif arguments.command == "sync":
            snapshot = client.sync()
            counts = snapshot["source_counts"]
            print("WHOOP sync succeeded.")
            print(f"Private snapshot: {client.snapshot_path}")
            print(
                "Records retained: "
                f"{counts['scored_recoveries']} scored recoveries, "
                f"{counts['scored_primary_sleeps']} primary sleeps, "
                f"{counts['scored_naps']} naps."
            )
    except WhoopError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
