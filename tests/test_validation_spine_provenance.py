"""Provenance aggregates must fail closed when a source commit is unknown."""

from pathlib import Path

from validation_spine.artifacts import build_artifact_provenance


def test_provenance_fails_closed_without_a_git_commit(tmp_path: Path) -> None:
    (tmp_path / "pymdp.yaml").write_text("random_seed: 1\n", encoding="utf-8")
    provenance = build_artifact_provenance(tmp_path)
    assert provenance["all_source_commits"] is False
