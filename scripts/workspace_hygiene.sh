#!/usr/bin/env bash
# Workspace hygiene: see scripts/workspace_hygiene.py for the checks.
exec python "$(dirname "$0")/workspace_hygiene.py" "$@"
