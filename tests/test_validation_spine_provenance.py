"""Provenance aggregates must fail closed when a source commit is unknown."""

import json
from pathlib import Path

from validation_spine.artifacts import (
    build_artifact_provenance,
    validate_artifact_provenance,
)


def test_provenance_fails_closed_without_a_git_commit(tmp_path: Path) -> None:
    (tmp_path / "pymdp.yaml").write_text("random_seed: 1\n", encoding="utf-8")
    provenance = build_artifact_provenance(tmp_path)
    assert provenance["all_source_commits"] is False


def test_saved_provenance_with_unknown_commit_is_rejected(tmp_path: Path) -> None:
    """A stored aggregate cannot launder the ``unknown`` sentinel into a present commit."""
    provenance = build_artifact_provenance(tmp_path)
    provenance["all_source_commits"] = True  # simulate a stale or hand-edited payload
    path = tmp_path / "output" / "data" / "artifact_provenance.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(provenance), encoding="utf-8")
    issues = validate_artifact_provenance(tmp_path)
    assert any("missing source commit" in issue for issue in issues)
