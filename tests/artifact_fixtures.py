"""Real source staging and live-output custody helpers for tests."""

from __future__ import annotations

import contextlib
import shutil
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

_CUSTODY_LOCK_NAME = ".artifact.lock"


def stage_source_project(source_root: Path, destination: Path) -> Path:
    """Copy authored project inputs without repository or runtime output state."""
    shutil.copytree(
        source_root,
        destination,
        ignore=shutil.ignore_patterns(
            ".git",
            ".venv",
            "output",
            "__pycache__",
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
            ".coverage*",
            "htmlcov",
        ),
    )
    return destination


def _ignore_custody_lock(live: Path) -> Callable[[str, list[str]], set[str]]:
    def _ignore(directory: str, names: list[str]) -> set[str]:
        if Path(directory) == live and _CUSTODY_LOCK_NAME in names:
            return {_CUSTODY_LOCK_NAME}
        return set()

    return _ignore


def _clear_output_contents(live: Path) -> None:
    """Remove every child of ``output/`` except the persistent custody lock."""
    for child in list(live.iterdir()):
        if child.name == _CUSTODY_LOCK_NAME:
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


@contextlib.contextmanager
def preserve_live_output(project_root: Path) -> Iterator[Path]:
    """Snapshot ``output/`` and restore it byte-for-byte after a mutating test.

    The session custody lock (``output/.artifact.lock``) is excluded from the
    snapshot and kept in place with the same inode so the held lease binding
    stays valid across the restore. If ``output/`` did not exist before the
    test, any tree the test created is removed on exit.
    """
    root = Path(project_root).resolve()
    live = root / "output"
    snapshot_parent = Path(tempfile.mkdtemp(prefix="opd-output-snapshot-"))
    snapshot = snapshot_parent / "output"
    existed = live.is_dir() and not live.is_symlink()
    if existed:
        try:
            shutil.copytree(
                live,
                snapshot,
                symlinks=True,
                copy_function=shutil.copy2,
                ignore=_ignore_custody_lock(live),
            )
        except BaseException:
            shutil.rmtree(snapshot_parent, ignore_errors=True)
            raise
    try:
        yield live
    finally:
        try:
            if not existed:
                if live.is_symlink() or live.is_file():
                    live.unlink()
                elif live.is_dir():
                    shutil.rmtree(live)
            else:
                if live.is_symlink() or live.is_file():
                    live.unlink()
                live.mkdir(parents=True, exist_ok=True)
                _clear_output_contents(live)
                shutil.copytree(
                    snapshot,
                    live,
                    symlinks=True,
                    copy_function=shutil.copy2,
                    dirs_exist_ok=True,
                )
                shutil.copystat(snapshot, live)
        finally:
            shutil.rmtree(snapshot_parent, ignore_errors=True)
