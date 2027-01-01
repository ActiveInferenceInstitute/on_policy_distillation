from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from analysis import run_analysis
from artifact_fixtures import stage_source_project
from simulation.si_runner import pymdp_available, run_and_persist
from visualizations.figures import generate_all_figures


def _isolated_project(project_root: Path, tmp_path: Path) -> Path:
    """Authored project inputs plus the prepared output tree, isolated from live state."""
    root = stage_source_project(project_root, tmp_path / "project")
    shutil.copytree(project_root / "output", root / "output")
    return root


def _run_pipeline_artifacts(root: Path) -> list[Path]:
    from manuscript.sheaf import compose_all_sections

    if pymdp_available():
        run_and_persist(root)
    run_analysis(root)
    compose_all_sections(root)
    return generate_all_figures(root)


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_analytical_sweep_writes_csv(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    # use project root logic but write under tmp by copying approach
    paths = run_analysis(root)
    assert paths["parameter_sweep"].exists()


@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_figures_after_pipeline_artifacts(project_root: Path, tmp_path: Path) -> None:
    root = _isolated_project(project_root, tmp_path)
    figs = _run_pipeline_artifacts(root)
    assert len(figs) >= 3
    assert all(p.exists() for p in figs)
    heatmap = root / "output" / "figures" / "sheaf_coverage_heatmap.png"
    assert heatmap in figs
    assert heatmap.exists()


@pytest.mark.requires_chain
@pytest.mark.render_slow
@pytest.mark.artifact_slow
def test_figures_after_pipeline_artifacts_preserves_live_tree_aggregates(
    project_root: Path, tmp_path: Path
) -> None:
    """Regression for #71: the live-root pipeline run must not leave shared artifacts stale."""
    from gates.aggregate_rederivation import aggregates_consistent
    from roadmap_tracks.integration_audit import validate_manuscript_staleness_report

    diagnostics = project_root / "output" / "reports" / "pymdp_runtime_diagnostics.json"
    before = diagnostics.read_bytes() if diagnostics.is_file() else None
    assert aggregates_consistent(project_root) is True
    test_figures_after_pipeline_artifacts(project_root, tmp_path)
    assert aggregates_consistent(project_root) is True
    assert validate_manuscript_staleness_report(project_root, require_fresh=False) == []
    after = diagnostics.read_bytes() if diagnostics.is_file() else None
    assert after == before
