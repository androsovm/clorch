"""Clorch — dashboard for multiple Claude Code sessions."""

from importlib.metadata import PackageNotFoundError, version as _pkg_version

try:
    # Single source of truth: the version declared in pyproject.toml and
    # recorded in the installed distribution's metadata. Hardcoding it here
    # duplicates that value, and the copy drifts — it sat at 0.2.0 while
    # pyproject.toml said 0.4.0, so `clorch --version` misreported a genuine
    # 0.4.0 install and made version-dependent bug reports untrustworthy.
    __version__ = _pkg_version("clorch")
except PackageNotFoundError:  # pragma: no cover - running from a source tree
    __version__ = "0.0.0+unknown"
