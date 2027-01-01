"""Regression coverage for the ``mutates_artifacts`` live-output isolation fixture."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from artifact_fixtures import preserve_live_output

PROJECT_ROOT = Path(__file__).resolve().parents[1]
_LIVE_OUTPUT = PROJECT_ROOT / "output"
_DIAGNOSTICS = _LIVE_OUTPUT / "reports" / "pymdp_runtime_diagnostics.json"
_PROBE = _LIVE_OUTPUT / "data" / "_isolation_probe.json"
_BASELINE: dict[str, object] = {}


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_mutating_artifact_fixture_restores_live_output_after_mutation() -> None:
    """A marked test writes live pipeline output; the autouse fixture must undo it."""
    _BASELINE["output_existed"] = _LIVE_OUTPUT.is_dir()
    _BASELINE["diagnostics"] = _DIAGNOSTICS.read_bytes() if _DIAGNOSTICS.is_file() else None

    _DIAGNOSTICS.parent.mkdir(parents=True, exist_ok=True)
    _DIAGNOSTICS.write_bytes(b'{"mutated_by_isolation_regression": true}\n')
    _PROBE.parent.mkdir(parents=True, exist_ok=True)
    _PROBE.write_text('{"probe": true}\n', encoding="utf-8")

    assert _DIAGNOSTICS.read_bytes() == b'{"mutated_by_isolation_regression": true}\n'
    assert _PROBE.is_file()


def test_live_output_is_restored_after_mutating_test() -> None:
    """Following test observes the pre-mutation output bytes and no leaked files."""
    if not _BASELINE:
        pytest.skip("requires the preceding mutating regression test in this module")
    assert _LIVE_OUTPUT.is_dir() is _BASELINE["output_existed"]
    assert not _PROBE.exists()
    expected = _BASELINE["diagnostics"]
    if expected is None:
        assert not _DIAGNOSTICS.exists()
    else:
        assert _DIAGNOSTICS.read_bytes() == expected


def test_preserve_live_output_handles_absent_tree_and_keeps_custody_lock(tmp_path: Path) -> None:
    """Direct helper contract: absent output is removed, existing bytes/mtime/lock survive."""
    absent_root = tmp_path / "absent"
    absent_root.mkdir()
    with preserve_live_output(absent_root):
        created = absent_root / "output" / "data" / "created.json"
        created.parent.mkdir(parents=True)
        created.write_text("{}\n", encoding="utf-8")
    assert not (absent_root / "output").exists()

    existing_root = tmp_path / "existing"
    output = existing_root / "output"
    payload = output / "reports" / "diagnostics.json"
    payload.parent.mkdir(parents=True)
    original = b'{"construction_count": 2}\n'
    payload.write_bytes(original)
    os.utime(payload, (1_700_000_000, 1_700_000_000))
    original_mtime_ns = payload.stat().st_mtime_ns
    lock = output / ".artifact.lock"
    lock.write_bytes(b"")
    lock_inode = lock.stat().st_ino

    with preserve_live_output(existing_root) as live:
        live_payload = live / "reports" / "diagnostics.json"
        live_payload.write_bytes(b'{"construction_count": 1}\n')
        (live / "figures").mkdir()
        (live / "figures" / "probe.png").write_bytes(b"png")
        assert live_payload.read_bytes() != original

    assert payload.read_bytes() == original
    assert payload.stat().st_mtime_ns == original_mtime_ns
    assert not (output / "figures").exists()
    assert lock.stat().st_ino == lock_inode
    assert json.loads(payload.read_text(encoding="utf-8"))["construction_count"] == 2
