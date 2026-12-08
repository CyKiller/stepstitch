"""The facts the Security page shows, read from what the host holds.

Only keys the host can back are present. A fact it cannot know (no report yet, no version
metadata, a purge interval nobody told it) is an omitted key, never a null or a made-up
zero. Counts that are truly zero stay: ``scrub_refusals_7d`` is a real fact whenever the
audit table exists, which on a host it always does.
"""
from __future__ import annotations

import json
import pathlib
import re
from datetime import datetime, timedelta, timezone
from importlib import metadata
from typing import Any, Awaitable, Callable, Dict, Optional

FetchOneFn = Callable[..., Awaitable[Any]]
FetchAllFn = Callable[..., Awaitable[Any]]

SERVICE_DISTRIBUTION = "stepstitch-service"
REFUSAL_WINDOW_DAYS = 7
# How many of the newest reports are read to find the newest SDK version. Cheap on purpose.
SDK_SCAN_LIMIT = 5
# The version is shown as plain text on the Security page; a reporter chose the string.
SDK_VERSION_MAX = 40
# Where the package's own pyproject.toml sits when this module runs from a source checkout
# (service/pyproject.toml beside service/stepstitch_service/). An installed wheel has none.
SOURCE_PYPROJECT = pathlib.Path(__file__).resolve().parents[2] / "pyproject.toml"
_PROJECT_NAME = re.compile(r'^name\s*=\s*"([^"]+)"', re.MULTILINE)
_PROJECT_VERSION = re.compile(r'^version\s*=\s*"([^"]+)"', re.MULTILINE)


def service_version(pyproject: pathlib.Path = SOURCE_PYPROJECT) -> Optional[str]:
    """The version of the code that is running. From a source checkout (an editable
    install, or the repository on the path) that is the version in the package's own
    pyproject.toml: an installed distribution's metadata can be an older release. Otherwise
    the installed distribution's version, or None when there is neither."""
    try:
        text = pyproject.read_text(encoding="utf-8")
    except OSError:
        text = ""
    name, version = _PROJECT_NAME.search(text), _PROJECT_VERSION.search(text)
    if name and version and name.group(1) == SERVICE_DISTRIBUTION:
        return version.group(1)
    try:
        return metadata.version(SERVICE_DISTRIBUTION)
    except metadata.PackageNotFoundError:
        return None


def _iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def _sdk_version(rows: Any) -> Optional[str]:
    for (raw,) in rows or []:
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else (raw or {})
        except ValueError:
            continue
        version = parsed.get("sdk_version") if isinstance(parsed, dict) else None
        if isinstance(version, str):
            text = "".join(ch for ch in version if ch.isprintable()).strip()
            if text:
                return text[:SDK_VERSION_MAX]
    return None


async def posture(
    *,
    fetchone: FetchOneFn,
    fetchall: FetchAllFn,
    profile: str,
    retention_days: int,
    purge_interval_hours: Optional[float] = None,
    now: Optional[datetime] = None,
    count_scrub_refusals: bool = True,
) -> Dict[str, Any]:
    """The Security page's facts. ``now`` is injectable so a test controls the 7-day window.

    ``count_scrub_refusals`` is False when the host has no durable audit sink: refusals are
    then never written to the table, and a count of 0 would be a number it cannot back."""
    clock = now or datetime.now(timezone.utc)
    out: Dict[str, Any] = {"profile": profile, "retention_days": retention_days}
    if purge_interval_hours is not None:
        out["purge_interval_hours"] = purge_interval_hours

    newest = await fetchone("SELECT MAX(created_at) FROM stepstitch_traces", ())
    if newest and newest[0] is not None:
        out["last_report_at"] = _iso(newest[0])

    if count_scrub_refusals:
        refusals = await fetchone(
            "SELECT count(*) FROM stepstitch_audit WHERE action = ? AND created_at >= ?",
            ("stepstitch.scrub_reject", clock - timedelta(days=REFUSAL_WINDOW_DAYS)))
        out["scrub_refusals_7d"] = int(refusals[0]) if refusals else 0

    version = service_version()
    if version is not None:
        out["service_version"] = version

    sdk = _sdk_version(await fetchall(
        "SELECT trace_metadata FROM stepstitch_traces ORDER BY created_at DESC "
        f"LIMIT {SDK_SCAN_LIMIT}", ()))
    if sdk is not None:
        out["sdk_version"] = sdk

    users = await fetchone("SELECT COUNT(DISTINCT user_id) FROM stepstitch_traces", ())
    out["distinct_users"] = int(users[0]) if users else 0
    return out
