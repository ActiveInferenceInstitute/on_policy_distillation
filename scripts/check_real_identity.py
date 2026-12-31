"""Qualify the optional real-valued witness against existing analytical artifacts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gates.real_identity import qualify_real_identity
from orchestration.artifact_lock import artifact_lease


def _publish_receipt(path: Path, receipt: dict) -> None:
    """Keep prior evidence intact and never write through a receipt link."""
    if path.resolve() != path or (path.exists() and not path.is_file()):
        raise ValueError("expected a regular receipt path inside the project")
    content = (json.dumps(receipt, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with pending:
            pending.write(content)
            pending.flush()
            os.fsync(pending.fileno())
        if path.exists() and path.read_bytes() != content:
            backup = path.with_name(f"{path.name}.{uuid4().hex}.previous")
            os.link(path, backup, follow_symlinks=False)
        os.replace(pending.name, path)
    finally:
        Path(pending.name).unlink(missing_ok=True)


def main() -> int:
    """Write a receipt for this check only after all evidence has passed."""
    try:
        with artifact_lease(ROOT):
            receipt = qualify_real_identity(ROOT)
            path = ROOT / "output/reports/lean_real_identity.json"
            _publish_receipt(path, receipt)
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Real identity check failed: {exc}", file=sys.stderr)
        failure = exc if isinstance(exc, subprocess.CalledProcessError) else exc.__cause__
        if isinstance(failure, subprocess.CalledProcessError):
            print((failure.output or "")[-1600:], file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
