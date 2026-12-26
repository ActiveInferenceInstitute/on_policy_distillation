"""Semantic extension artifact tests."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml
from PIL import Image, ImageChops, ImageSequence


def _ontology_project(tmp_path: Path) -> Path:
    from manuscript.sheaf.manifest import load_manifest

    source = Path(__file__).resolve().parents[1]
    manifest_rel = Path("docs/manuscript/sheaf/manifest.yaml")
    (tmp_path / manifest_rel).parent.mkdir(parents=True)
    shutil.copyfile(source / manifest_rel, tmp_path / manifest_rel)
    (tmp_path / "gnn").mkdir()
    for path in (source / "gnn").glob("*.gnn.md"):
        shutil.copyfile(path, tmp_path / "gnn" / path.name)
    manifest = load_manifest(tmp_path / manifest_rel, project_root=tmp_path)
    for section in manifest.sections:
        binding = section.tracks.get("ontology")
        if binding:
            destination = tmp_path / binding
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / binding, destination)
    return tmp_path


def test_validate_all_gnn_ontology_covers_si_tmaze(tmp_path: Path) -> None:
    from ontology.bindings import validate_all_gnn_ontology

    root = _ontology_project(tmp_path)
    assert validate_all_gnn_ontology(root) == []
    gnn_path = root / "gnn" / "si_tmaze.gnn.md"
    original = gnn_path.read_text(encoding="utf-8")
    gnn_path.write_text(original.replace("q_pi=PolicyPosterior", "q_pi=HiddenState"), encoding="utf-8")
    gaps = validate_all_gnn_ontology(root)
    assert any("si_tmaze" in gap and "PolicyPosterior" in gap for gap in gaps)


def test_validate_all_gnn_ontology_rejects_extra_section_alias(tmp_path: Path) -> None:
    from ontology.bindings import resolve_model_ontology_path, validate_all_gnn_ontology

    root = _ontology_project(tmp_path)
    ontology_path = resolve_model_ontology_path(root, "si_tmaze")
    ontology_path.write_text(
        ontology_path.read_text(encoding="utf-8") + "\nalien_alias: HiddenState\n", encoding="utf-8"
    )
    gaps = validate_all_gnn_ontology(root)
    assert any("alien_alias" in gap for gap in gaps)


@pytest.mark.parametrize("model_id", ["bernoulli_toy", "si_tmaze", "graph_world"])
def test_model_ontology_resolver_follows_relocated_binding_and_detects_term_drift(
    tmp_path: Path, model_id: str
) -> None:
    from manuscript.sheaf.manifest import load_manifest_data
    from ontology.bindings import load_section_ontology, resolve_model_ontology_path, validate_all_gnn_ontology
    from roadmap_tracks.integration_audit import build_cross_track_symbol_table

    root = _ontology_project(tmp_path)
    assert validate_all_gnn_ontology(root) == []
    original_path = resolve_model_ontology_path(root, model_id)
    original_text = original_path.read_text(encoding="utf-8")
    relocated = root / "bindings" / f"{model_id}.yaml"
    relocated.parent.mkdir()
    relocated.write_text(original_text, encoding="utf-8")
    manifest_path = root / "docs" / "manuscript" / "sheaf" / "manifest.yaml"
    manifest = load_manifest_data(manifest_path)
    section = next(
        section
        for section in manifest["sections"]
        if section.get("tracks", {}).get("ontology") == original_path.relative_to(root).as_posix()
    )
    section["tracks"]["ontology"] = relocated.relative_to(root).as_posix()
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    assert resolve_model_ontology_path(root, model_id) == relocated
    assert validate_all_gnn_ontology(root) == []

    terms = load_section_ontology(relocated)
    variable = next(iter(terms))
    terms[variable] = "UnmappedTerm"
    relocated.write_text(yaml.safe_dump(terms, sort_keys=False), encoding="utf-8")
    assert original_path.read_text(encoding="utf-8") == original_text
    assert any(model_id in gap and variable in gap for gap in validate_all_gnn_ontology(root))
    table = build_cross_track_symbol_table(root)
    row = next(row for row in table["rows"] if row["model"] == model_id and row["symbol"] == variable)
    assert row["section_ontology_path"] == relocated.relative_to(root).as_posix()
    assert row["term_consistent"] is False
    assert table["all_consistent"] is False


def test_graph_world_binding_cannot_be_replaced_by_generic_appendix_ontology(tmp_path: Path) -> None:
    from manuscript.sheaf.manifest import load_manifest_data
    from ontology.bindings import validate_all_gnn_ontology

    root = _ontology_project(tmp_path)
    manifest_path = root / "docs" / "manuscript" / "sheaf" / "manifest.yaml"
    manifest = load_manifest_data(manifest_path)
    generic = next(section for section in manifest["sections"] if section["id"] == "appendix_full_sheaf")
    graph = next(section for section in manifest["sections"] if section["id"] == "results_invariants")
    graph["tracks"]["ontology"] = generic["tracks"]["ontology"]
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    assert any("graph_world" in gap and "section ontology" in gap for gap in validate_all_gnn_ontology(root))


@pytest.mark.parametrize("mutation", ["missing", "ambiguous", "not_composed", "not_rendered"])
def test_model_ontology_resolver_rejects_noncanonical_binding(tmp_path: Path, mutation: str) -> None:
    import copy

    from manuscript.sheaf.manifest import load_manifest_data
    from ontology.bindings import resolve_model_ontology_path, validate_all_gnn_ontology

    root = _ontology_project(tmp_path)
    manifest_path = root / "docs" / "manuscript" / "sheaf" / "manifest.yaml"
    manifest = load_manifest_data(manifest_path)
    graph = next(section for section in manifest["sections"] if section["id"] == "results_invariants")
    if mutation == "missing":
        del graph["tracks"]["ontology"]
    elif mutation == "ambiguous":
        manifest["sections"].append(copy.deepcopy(graph))
    elif mutation == "not_composed":
        graph["compose"] = False
    else:
        graph["track_order"] = ["prose"]
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match="graph_world"):
        resolve_model_ontology_path(root, "graph_world")
    assert any("cannot resolve canonical ontology binding" in gap for gap in validate_all_gnn_ontology(root))


@pytest.mark.requires_pymdp
@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_policy_comparison_artifact_records_comparison_only_planners(project_root: Path) -> None:
    from simulation.si_runner import pymdp_available
    from simulation.si_artifacts import write_policy_comparison
    from simulation.pymdp_config import load_pymdp_config

    if not pymdp_available():
        pytest.skip("pymdp not installed")

    path = write_policy_comparison(project_root, seeds=(0,))
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert path.relative_to(project_root).as_posix() == "output/data/si_policy_comparison.json"
    assert payload["scope"] == "comparison_only"
    assert payload["canonical_planner"] == "sophisticated_inference"
    assert {row["planner"] for row in payload["runs"]} == {"sophisticated_inference", "vanilla"}
    assert {row["horizon"] for row in payload["runs"]} == {load_pymdp_config(project_root).planning_horizon}
    assert all("goal_reached" in row and "mean_belief_entropy" in row for row in payload["runs"])
    assert all(row["role"] == "validation_comparison" for row in payload["runs"])
    assert payload["summary"]["run_count"] == 2
    assert payload["summary"]["vanilla_role"] == "comparison_only"


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_graph_world_extension_writes_real_summary_and_trace(project_root: Path) -> None:
    from simulation.graph_world import write_graph_world_artifacts

    paths = write_graph_world_artifacts(project_root)
    summary = json.loads(paths["summary"].read_text(encoding="utf-8"))
    trace = json.loads(paths["trace"].read_text(encoding="utf-8"))

    assert summary["status"] == "ok"
    assert summary["node_count"] >= 4
    assert summary["goal_reached"] is True
    assert trace["steps"]
    assert "not_implemented" not in json.dumps(summary)


@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_animation_extension_renders_distinct_trace_frames(project_root: Path) -> None:
    from simulation.graph_world import write_graph_world_artifacts
    from visualizations.animation import (
        validate_animation_frame_deltas,
        write_animation_frame_deltas,
        write_belief_trajectory_gif,
    )

    write_graph_world_artifacts(project_root)
    gif_path = write_belief_trajectory_gif(project_root)
    deltas_path = write_animation_frame_deltas(project_root)
    deltas = json.loads(deltas_path.read_text(encoding="utf-8"))

    with Image.open(gif_path) as image:
        frames = [frame.convert("RGB") for frame in ImageSequence.Iterator(image)]

    assert len(frames) >= 3
    assert any(ImageChops.difference(frames[0], frame).getbbox() is not None for frame in frames[1:])
    assert deltas["all_nonzero"] is True
    assert validate_animation_frame_deltas(project_root) == []


@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_animation_frame_delta_manifest_rejects_static_manifest(project_root: Path) -> None:
    from simulation.graph_world import write_graph_world_artifacts
    from visualizations.animation import (
        validate_animation_frame_deltas,
        write_animation_frame_deltas,
        write_belief_trajectory_gif,
    )

    write_graph_world_artifacts(project_root)
    write_belief_trajectory_gif(project_root)
    path = write_animation_frame_deltas(project_root)
    original = path.read_text(encoding="utf-8")
    try:
        payload = json.loads(original)
        payload["rows"][0]["nonzero"] = False
        payload["all_nonzero"] = False
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        issues = validate_animation_frame_deltas(project_root)
    finally:
        path.write_text(original, encoding="utf-8")

    assert any("static adjacent frames" in issue or "stale" in issue for issue in issues)


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_validate_outputs_rejects_graph_world_summary_trace_mismatch(project_root: Path) -> None:
    from gates.validation import validate_outputs
    from simulation.graph_world import write_graph_world_artifacts

    paths = write_graph_world_artifacts(project_root)
    summary = json.loads(paths["summary"].read_text(encoding="utf-8"))
    original = paths["summary"].read_text(encoding="utf-8")
    try:
        summary["steps"] = 999
        paths["summary"].write_text(json.dumps(summary, indent=2), encoding="utf-8")
        checks = validate_outputs(project_root)
    finally:
        paths["summary"].write_text(original, encoding="utf-8")

    assert checks["si_graph_world_schema"] is False


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_pymdp_runtime_diagnostics_classifies_known_sample_and_rejects_unexpected(
    project_root: Path,
) -> None:
    """Exercise both halves of the runtime-diagnostics classifier.

    Whether a construction emits a warning is upstream pymdp's property, so
    "a known warning must appear" would assert someone else's release notes:
    pymdp 1.0.4 stopped emitting the JAX static-field warning that 1.0.1-1.0.3
    emitted, and the old ``known_warning_count >= 1`` assertion failed against a
    correctly classified, warning-free run. The check therefore has two halves.
    First, the classifier must classify a synthetic sample of the audited
    upstream warning (a fixture this repository controls) as known, and must
    still count an uncatalogued warning as unexpected and fail validation.
    Second, a real construction in the installed environment must emit no
    unknown/unclassified warning, so a *new* upstream warning still fails the
    check instead of passing it.
    """
    from simulation.pymdp_config import load_pymdp_config
    from simulation.pymdp_runtime import (
        construct_agent_with_diagnostics,
        validate_runtime_diagnostics,
        write_runtime_diagnostics,
    )
    from simulation.tmaze_model import build_tmaze_generative_model, spec_from_config

    cfg = load_pymdp_config(project_root)
    model = build_tmaze_generative_model(cfg)
    spec = spec_from_config(cfg)
    diagnostics_path = project_root / "output" / "reports" / "pymdp_runtime_diagnostics.json"
    original = diagnostics_path.read_text(encoding="utf-8") if diagnostics_path.is_file() else None

    def known_sample_factory(**kwargs):
        import warnings
        from pymdp.agent import Agent

        # The audited upstream warning text, replayed from a sample this test
        # controls; the installed release may no longer emit it (see docstring).
        warnings.warn("A JAX array is being set as static", UserWarning, stacklevel=2)
        return Agent(**kwargs)

    def noisy_factory(**kwargs):
        import warnings
        from pymdp.agent import Agent

        warnings.warn("unexpected agent construction warning", UserWarning, stacklevel=2)
        return Agent(**kwargs)

    def construct(context: str, agent_factory=None):
        _, record = construct_agent_with_diagnostics(
            project_root,
            config=cfg,
            model=model,
            policy_len=spec.policy_len,
            context=context,
            agent_factory=agent_factory,
        )
        return record

    try:
        known_sample = construct("known_sample", known_sample_factory)
        environment = construct("environment")
        payload = json.loads(
            write_runtime_diagnostics(project_root, [known_sample, environment]).read_text(encoding="utf-8")
        )
        assert payload["known_warning_count"] >= 1
        assert payload["unexpected_warning_count"] == 0
        assert validate_runtime_diagnostics(project_root) == []

        unexpected = construct("negative_control", noisy_factory)
        payload = json.loads(write_runtime_diagnostics(project_root, [unexpected]).read_text(encoding="utf-8"))
        assert payload["unexpected_warning_count"] == 1
        assert any("unexpected warning" in issue for issue in validate_runtime_diagnostics(project_root))
    finally:
        if original is None:
            diagnostics_path.unlink(missing_ok=True)
        else:
            diagnostics_path.write_text(original, encoding="utf-8")


@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_policy_comparison_uses_configured_grid_and_writes_posterior_rows(project_root: Path) -> None:
    from simulation.pymdp_config import load_pymdp_config
    from simulation.si_artifacts import write_policy_comparison, write_policy_posterior_grid

    cfg = load_pymdp_config(project_root)
    path = write_policy_comparison(project_root)
    grid_path = write_policy_posterior_grid(project_root)
    payload = json.loads(path.read_text(encoding="utf-8"))
    posterior = json.loads(grid_path.read_text(encoding="utf-8"))

    assert payload["summary"]["planners"] == sorted(cfg.validation_comparison.planners)
    assert payload["summary"]["horizons"] == [cfg.planning_horizon]
    assert payload["summary"]["seeds"] == sorted(cfg.validation_comparison.seeds)
    assert payload["summary"]["run_count"] == (
        len(cfg.validation_comparison.planners) * len(cfg.validation_comparison.seeds)
    )
    assert posterior["schema"] == "template_active_inference.pymdp_policy_posterior_grid.v1"
    assert posterior["row_count"] >= 1
    assert posterior["all_available_posteriors_normalized"] is True
    assert {row["planner"] for row in posterior["rows"]} == {"sophisticated_inference", "vanilla"}


@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_validate_outputs_rejects_unnormalized_policy_posterior(project_root: Path) -> None:
    from gates.validation import validate_outputs
    from simulation.si_artifacts import write_policy_comparison, write_policy_posterior_grid

    write_policy_comparison(project_root)
    path = write_policy_posterior_grid(project_root)
    original = path.read_text(encoding="utf-8")
    try:
        payload = json.loads(original)
        row = next(row for row in payload["rows"] if row["posterior_available"])
        row["q_pi"] = [0.8, 0.8]
        row["q_pi_sum"] = 1.6
        row["normalized"] = False
        payload["all_available_posteriors_normalized"] = False
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        checks = validate_outputs(project_root)
    finally:
        path.write_text(original, encoding="utf-8")

    assert checks["pymdp_policy_posterior_grid_schema"] is False


@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_validate_outputs_rejects_missing_grid_cell(project_root: Path) -> None:
    from gates.validation import validate_outputs
    from simulation.si_artifacts import write_policy_comparison, write_policy_posterior_grid

    write_policy_comparison(project_root)
    path = write_policy_posterior_grid(project_root)
    # Exercise the PRODUCTION full path (validate_outputs with no `only=`), not the
    # lazy selected path — a prior fix lived only in the selected path and the
    # production gate stayed weak (cross-vendor caught the green-wash).
    baseline = validate_outputs(project_root)
    assert baseline["pymdp_policy_posterior_grid_schema"] is True
    original = path.read_text(encoding="utf-8")
    try:
        payload = json.loads(original)
        payload["rows"] = [row for row in payload["rows"] if row["planner"] != "vanilla"]
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        checks = validate_outputs(project_root)
    finally:
        path.write_text(original, encoding="utf-8")

    assert checks["pymdp_policy_posterior_grid_schema"] is False


# --- AI-ANIMATION-HASH-2: per-frame hash + duplicate-frame guard ---------------


@pytest.mark.requires_chain
def test_animation_frame_deltas_carries_per_frame_hash_and_metadata(project_root: Path) -> None:
    """Write-path: the builder emits a passing artifact with per-frame hash + metadata."""
    from visualizations.animation import build_animation_frame_deltas, validate_animation_frame_deltas

    payload = build_animation_frame_deltas(project_root)
    assert payload["frame_count"] >= 2
    assert payload["all_nonzero"] is True
    assert payload["all_hashes_distinct"] is True
    for frame in payload["frames"]:
        assert {"index", "width", "height", "sha256"} <= set(frame)
        assert len(frame["sha256"]) == 64
    for row in payload["rows"]:
        assert row["hashes_differ"] is True
        assert row["from_hash"] != row["to_hash"]
    # The honest live artifact passes the strengthened validator.
    assert validate_animation_frame_deltas(project_root) == []


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_validate_outputs_rejects_duplicate_animation_frame_hash(project_root: Path) -> None:
    """NC (production path): two consecutive identical frame hashes must fail the gate."""
    from gates.validation import validate_outputs

    path = project_root / "output" / "data" / "animation_frame_deltas.json"
    baseline = validate_outputs(project_root)
    assert baseline["animation_frame_deltas_schema"] is True
    original = path.read_text(encoding="utf-8")
    try:
        payload = json.loads(original)
        # Inject a static/duplicate adjacent frame: copy the first frame's hash
        # onto the second frame so a consecutive pair becomes identical.
        dup = payload["frames"][0]["sha256"]
        payload["frames"][1]["sha256"] = dup
        payload["rows"][0]["to_hash"] = dup
        payload["rows"][0]["hashes_differ"] = payload["rows"][0]["from_hash"] != dup
        if len(payload["rows"]) > 1:
            payload["rows"][1]["from_hash"] = dup
            payload["rows"][1]["hashes_differ"] = dup != payload["rows"][1]["to_hash"]
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        checks = validate_outputs(project_root)
    finally:
        path.write_text(original, encoding="utf-8")

    assert checks["animation_frame_deltas_schema"] is False


# --- AI-PYMDP-RUNTIME-3: categorized inference/fallback rows --------------------


@pytest.mark.requires_chain
def test_runtime_diagnostics_emit_categorized_inference_rows(project_root: Path) -> None:
    """Write-path: build_runtime_diagnostics fans records into explained categorized rows."""
    import json as _json

    from simulation.pymdp_runtime import (
        RUNTIME_ROW_CATEGORIES,
        _runtime_rows_explained,
        build_runtime_diagnostics,
    )

    live = project_root / "output" / "reports" / "pymdp_runtime_diagnostics.json"
    records = _json.loads(live.read_text(encoding="utf-8")).get("records") or []
    payload = build_runtime_diagnostics(records)
    categories = {row["category"] for row in payload["rows"]}
    assert {"construction", "inference", "backend"} <= categories
    assert categories <= RUNTIME_ROW_CATEGORIES
    for row in payload["rows"]:
        if row["category"] in {"inference", "fallback"}:
            assert row["reason"].strip()
    assert payload["all_rows_explained"] is True
    assert _runtime_rows_explained(payload["rows"]) is True

    # A fabricated backend error fans out a reasoned fallback row.
    faulted = [dict(records[0], backend_flags={"jax_backend_error": "RuntimeError"})] if records else []
    fb = build_runtime_diagnostics(faulted)
    if faulted:
        fallback_rows = [r for r in fb["rows"] if r["category"] == "fallback"]
        assert fallback_rows and all(r["reason"].strip() for r in fallback_rows)


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_validate_outputs_rejects_unexplained_inference_row(project_root: Path) -> None:
    """NC (production path): an inference row with a blank reason must fail the gate."""
    from gates.validation import validate_outputs

    path = project_root / "output" / "reports" / "pymdp_runtime_diagnostics.json"
    baseline = validate_outputs(project_root)
    assert baseline["pymdp_runtime_diagnostics_schema"] is True
    original = path.read_text(encoding="utf-8")
    try:
        payload = json.loads(original)
        inference_row = next(row for row in payload["rows"] if row["category"] == "inference")
        inference_row["reason"] = ""
        # Leave the stored aggregate True to prove the gate re-derives from rows.
        payload["all_rows_explained"] = True
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        checks = validate_outputs(project_root)
    finally:
        path.write_text(original, encoding="utf-8")

    assert checks["pymdp_runtime_diagnostics_schema"] is False


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_validate_outputs_rejects_unknown_runtime_category(project_root: Path) -> None:
    """NC (production path): an unknown diagnostic category must fail the gate."""
    from gates.validation import validate_outputs

    path = project_root / "output" / "reports" / "pymdp_runtime_diagnostics.json"
    original = path.read_text(encoding="utf-8")
    try:
        payload = json.loads(original)
        payload["rows"][0]["category"] = "totally_unknown_category"
        payload["all_rows_explained"] = True
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        checks = validate_outputs(project_root)
    finally:
        path.write_text(original, encoding="utf-8")

    assert checks["pymdp_runtime_diagnostics_schema"] is False


# --- AI-GNN-SHAPE-3: per-variable round-trip check -----------------------------


@pytest.mark.requires_chain
def test_gnn_lint_report_carries_round_trip_field(project_root: Path) -> None:
    """Write-path: build_gnn_lint_report emits a passing per-variable round-trip field."""
    from roadmap_tracks.formal_interop import (
        build_gnn_lint_report,
        roundtrip_payload_lossless,
        validate_formal_interop_artifacts,
    )

    payload = build_gnn_lint_report(project_root)
    assert payload["rows"]
    assert payload["all_round_trip_ok"] is True
    for row in payload["rows"]:
        assert row["round_trip_ok"] is True
    assert validate_formal_interop_artifacts(project_root) == []

    # The round-trip field is a real parse->write->parse check: empty dims break it.
    broken = {
        "section": "S",
        "version": "1",
        "name": "N",
        "variables": {"x": {"dims": [], "dtype": "float", "ontology": "HiddenState"}},
        "connections": [],
    }
    assert roundtrip_payload_lossless(broken) is False


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_validate_outputs_rejects_gnn_round_trip_break(project_root: Path) -> None:
    """NC (production path): a variable that fails the round-trip must fail the gate."""
    from gates.validation import validate_outputs

    path = project_root / "output" / "reports" / "gnn_lint_report.json"
    baseline = validate_outputs(project_root)
    assert baseline["gnn_lint_schema"] is True
    original = path.read_text(encoding="utf-8")
    try:
        payload = json.loads(original)
        # Break a single variable's round-trip while leaving the stored aggregate
        # True — the gate must re-derive the per-row contract.
        payload["rows"][0]["round_trip_ok"] = False
        payload["all_round_trip_ok"] = True
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        checks = validate_outputs(project_root)
    finally:
        path.write_text(original, encoding="utf-8")

    assert checks["gnn_lint_schema"] is False
