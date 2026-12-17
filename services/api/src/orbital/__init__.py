"""ORBITAL backend: orbital-mechanics API, MCP servers and the Claude assistant.

Educational use only: ORBITAL is not mission-planning, navigation or
operations software.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("orbital-api")
except PackageNotFoundError:  # pragma: no cover - only when run from an uninstalled tree
    __version__ = "0.0.0"

__all__ = ["__version__"]
