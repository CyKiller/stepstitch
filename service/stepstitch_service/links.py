"""Links from a failure's trace to the tickets, pull requests and CI runs that answer it.

A link is a pointer, never a fetch: the host stores the URL as text and returns it as text,
and nothing in this package opens it. Validation is therefore about what a console could do
with the string later (render it as an anchor), not about reachability. Only ``http`` and
``https`` URLs with a host are kept; ``javascript:``, ``data:``, protocol-relative and
credential-bearing URLs are refused.
"""
from __future__ import annotations

from typing import Any, Dict
from urllib.parse import urlsplit

KINDS = ("pull_request", "ticket", "ci_run", "other")
STATUSES = ("open", "claimed_fixed", "closed")

MAX_LABEL = 120
MAX_URL = 2000
_ALLOWED_SCHEMES = ("http", "https")


class LinkError(ValueError):
    """A link field the host refuses; the message names the field and the rule."""


def _label(value: Any) -> str:
    if not isinstance(value, str):
        raise LinkError("label must be text")
    label = value.strip()
    if not 1 <= len(label) <= MAX_LABEL:
        raise LinkError(f"label must be 1 to {MAX_LABEL} characters")
    return label


def _url(value: Any) -> str:
    if not isinstance(value, str):
        raise LinkError("url must be text")
    url = value.strip()
    if not url:
        raise LinkError("url is required")
    if len(url) > MAX_URL:
        raise LinkError(f"url must be at most {MAX_URL} characters")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url):
        raise LinkError("url must not contain spaces or control characters")
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port  # noqa: B018 - raises ValueError for a malformed port
    except ValueError as exc:
        raise LinkError("url is not valid") from exc
    if parts.scheme.lower() not in _ALLOWED_SCHEMES:
        raise LinkError("url must start with http:// or https://")
    if not host:
        raise LinkError("url must include a host")
    if parts.username is not None or parts.password is not None:
        raise LinkError("url must not carry credentials")
    return url


def validate_link(raw: Dict[str, Any], *, partial: bool = False) -> Dict[str, Any]:
    """Validate and normalize a link body.

    Returns only the fields present (and valid). On create (``partial=False``) ``label`` and
    ``url`` are required, ``kind`` defaults to ``other`` and ``status`` to ``open``. On update
    (``partial=True``) every field is optional but at least one must be given, and ``kind``
    is not changeable.
    """
    if not isinstance(raw, dict):
        raise LinkError("a link must be an object")
    out: Dict[str, Any] = {}
    if "label" in raw or not partial:
        out["label"] = _label(raw.get("label"))
    if "url" in raw or not partial:
        out["url"] = _url(raw.get("url"))
    if "kind" in raw or not partial:
        kind = raw.get("kind", "other")
        if partial:
            raise LinkError("kind cannot be changed")
        if kind not in KINDS:
            raise LinkError(f"kind must be one of {', '.join(KINDS)}")
        out["kind"] = kind
    if "status" in raw or not partial:
        status = raw.get("status", "open")
        if status not in STATUSES:
            raise LinkError(f"status must be one of {', '.join(STATUSES)}")
        out["status"] = status
    if partial and not out:
        raise LinkError("give at least one of label, url, status")
    return out


__all__ = ["KINDS", "STATUSES", "MAX_LABEL", "MAX_URL", "LinkError", "validate_link"]
