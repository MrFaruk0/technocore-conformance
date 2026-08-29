"""Local-first Technocore protocol conformance infrastructure."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("technocore-conformance")
except PackageNotFoundError:  # pragma: no cover - supports direct source execution
    __version__ = "0.1.0"
