"""The single place library code is allowed to read the wall clock."""

from __future__ import annotations

import os
from datetime import datetime, timezone

_FMT = "%Y-%m-%dT%H:%M:%S.%f"


def system_now() -> datetime:
    """UTC time parsed from TRACKER_NOW when set, else the wall clock.

    TRACKER_NOW format: YYYY-MM-DDTHH:MM:SS.mmmZ
    """
    raw = os.environ.get("TRACKER_NOW")
    if raw:
        s = raw
        if s.endswith("Z"):
            s = s[:-1]
        dt = datetime.strptime(s, _FMT)
        return dt.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc)
