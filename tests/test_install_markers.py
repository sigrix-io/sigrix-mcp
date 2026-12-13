"""An Intel Mac installs the package from wheels, with no compiler and no setting.

``cryptography`` reaches this package through ``mcp`` -> ``pyjwt[crypto]``, and
from 49.0.0 it publishes macOS wheels for Apple Silicon only. Uncapped, a fresh
``uvx sigrix-mcp`` on an Intel Mac picks a release it can only build from
source, with Rust, and stops (#23). The marker in ``pyproject.toml`` holds Intel
Macs on 48.0.1, the last release with a ``universal2`` wheel, and must not reach
any other machine, where it would hold back a security-sensitive package for no
reason.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"

INTEL_MAC_CAP = "cryptography<49; sys_platform == 'darwin' and platform_machine == 'x86_64'"


def _dependencies() -> list[str]:
    return list(tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["dependencies"])


def test_intel_macs_are_held_on_the_last_cryptography_with_an_x86_64_wheel() -> None:
    assert INTEL_MAC_CAP in _dependencies()


def test_cryptography_is_capped_nowhere_else() -> None:
    others = [dep for dep in _dependencies() if dep.startswith("cryptography") and dep != INTEL_MAC_CAP]
    assert others == [], others
