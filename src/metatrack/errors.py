"""Stable, machine-readable error hierarchy for metatrack."""

from __future__ import annotations


class TrackerError(Exception):
    """Base class for all metatrack errors.

    code: a stable machine code (snake_case string).
    message: a human string, available via str(exc).
    """

    code: str = "tracker_error"

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.message


class ValidationError(TrackerError):
    """bad_id, bad_state, bad_pct, bad_status, bad_url, empty_name,
    empty_tasks, duplicate_id, bad_manifest, bad_number, body_too_large
    """


class InvalidTransition(TrackerError):
    """cannot_rewind"""


class NotFound(TrackerError):
    """unknown_phase, unknown_task, no_plan"""


class LockTimeout(TrackerError):
    """lock_timeout"""


class CorruptPlan(TrackerError):
    """corrupt_plan"""


class PathEscape(TrackerError):
    """path_escape"""


class StorageError(TrackerError):
    """io_error (disk, permission). Never leaves a partial plan/check/token file."""
