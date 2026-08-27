"""The reported version must match the packaged version.

`__version__` was hardcoded in `src/clorch/__init__.py` and drifted: it read
0.2.0 while pyproject.toml declared 0.4.0, so `clorch --version` reported 0.2.0
on a genuine 0.4.0 install. Version-dependent bug reports become untrustworthy
when the tool misstates its own version.
"""

from __future__ import annotations

import re
from importlib.metadata import PackageNotFoundError, version as pkg_version
from pathlib import Path

import pytest

import clorch

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


def _declared_version() -> str:
    text = PYPROJECT.read_text(encoding="utf-8")
    # First top-level `version = "..."` under [project].
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
    assert match, "no version declared in pyproject.toml"
    return match.group(1)


def test_module_version_matches_pyproject():
    """The single source of truth is pyproject.toml."""
    try:
        installed = pkg_version("clorch")
    except PackageNotFoundError:
        pytest.skip("clorch not installed as a distribution")
    assert clorch.__version__ == installed


def test_no_hardcoded_version_literal_in_init():
    """Guard the regression: a literal here is what drifted last time."""
    init_src = (Path(clorch.__file__)).read_text(encoding="utf-8")
    hardcoded = re.search(r'^__version__\s*=\s*"[0-9]+\.[0-9]+', init_src, re.M)
    assert hardcoded is None, (
        "__version__ is hardcoded again — derive it from package metadata "
        "so it cannot drift from pyproject.toml"
    )


def test_declared_version_is_parseable():
    """Sanity: pyproject carries a version at all."""
    assert re.match(r"^\d+\.\d+", _declared_version())
