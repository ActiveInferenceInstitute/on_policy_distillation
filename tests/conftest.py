"""Shared fixtures for template_active_inference tests."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TESTS = Path(__file__).resolve().parent
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

os.environ.setdefault("MPLBACKEND", "Agg")


@pytest.fixture
def project_root() -> Path:
    return PROJECT_ROOT


@pytest.fixture
def tmp_output(tmp_path: Path) -> Path:
    out = tmp_path / "output"
    for sub in ("data", "figures", "simulations", "reports", "web"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    return out


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Skip chain-dependent tests in the fast lanes until the chain has run.

    Only the last step of the chain writes ``validation_report.json``. The full
    gate selects ``artifact_slow`` too, so it never skips here: without the
    generated tree these tests run and fail.
    """
    if item.get_closest_marker("requires_chain") is None:
        return
    if "not artifact_slow" not in item.config.getoption("markexpr"):
        return
    if not (PROJECT_ROOT / "output" / "reports" / "validation_report.json").is_file():
        pytest.skip("generated artifacts missing (run scripts/gate.py negative-controls, then chain)")


@pytest.fixture(autouse=True)
def isolate_mutating_artifact_tests(request: pytest.FixtureRequest):
    """Isolate live output and bootstrap cache around ``mutates_artifacts`` tests.

    Snapshots ``output/`` before the test and restores it byte-for-byte in a
    finally block (removing trees created from an absent output dir), so a test
    that writes live pipeline artifacts cannot leave later chunks/tests reading
    stale or half-regenerated state. Tracked-file mutations still use their
    existing per-test restores; the custody lock inode is preserved in place.
    """
    if request.node.get_closest_marker("mutates_artifacts") is None:
        yield
        return
    from artifact_fixtures import preserve_live_output
    from gate_support import evict_bootstrap

    root = PROJECT_ROOT.resolve()
    evict_bootstrap(root)
    try:
        with preserve_live_output(root):
            yield
    finally:
        evict_bootstrap(root)
