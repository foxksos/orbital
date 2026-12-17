"""Errors for requests that the physical model cannot answer."""

from __future__ import annotations

from collections.abc import Sequence


class DomainError(Exception):
    """A request is well-formed but outside what the model can answer.

    ``code`` is stable and machine-readable (for example ``outside_earth_soi``);
    ``message`` explains the problem to a person; ``loc`` names the offending
    field the way the request models spell it, e.g. ``("target", "radius_m")``.
    """

    def __init__(self, code: str, message: str, loc: Sequence[str | int] = ()) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.loc = tuple(loc)
