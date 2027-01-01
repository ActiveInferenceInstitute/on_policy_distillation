from pathlib import Path
import csv
import inspect
import json
import re

import pytest
from PIL import Image

from analytical.hyperparameters import lambda_grid, load_hyperparameters
from visualizations.figure_registry import figure_output_path, load_figure_registry, render_figure_markdown
from visualizations.figures import (
    FIGURE_GENERATORS,
    figure_distillation_divergence_geometry,
    figure_diversity_tradeoff,
    figure_energy_decomposition,
    figure_free_energy_curve,
    figure_ising_mi_curve,
    figure_opd_reader_map,
    figure_opd_situational_awareness,
    figure_opd_taxonomy_landscape,
    figure_scholarship_source_map,
    figure_semantic_gluing_graph,
    figure_sequential_shift_recovery,
    figure_sequential_shift_sensitivity,
    generate_all_figures,
    run_figure,
)
from visualizations.figures_interpretability import _taxonomy_label_offset
from visualizations.figures_sheaf import coverage_heatmap_payload, figure_sheaf_layers_overview
from visualizations.figures_validation import _compact_list_label


def _assert_png(path: Path, *, min_width: int = 400, min_height: int = 200) -> None:
    assert path.exists(), f"missing figure: {path}"
    assert path.stat().st_size > 5_000, f"figure too small: {path}"
    with Image.open(path) as img:
        width, height = img.size
        assert width >= min_width, f"{path.name} width {width} < {min_width}"
        assert height >= min_height, f"{path.name} height {height} < {min_height}"
        assert img.mode == "RGB", f"expected RGB after normalization, got {img.mode} for {path.name}"


def _assert_nonblank_png(path: Path) -> None:
    with Image.open(path) as img:
        extrema = img.convert("L").getextrema()
    assert extrema[0] < extrema[1], f"expected nonblank figure pixels for {path.name}"


def test_figure_generators_match_registry(project_root: Path) -> None:
    registry = load_figure_registry(project_root)
    assert set(FIGURE_GENERATORS) == set(registry)


def test_figure_registry_fail_closed_on_unknown_token(project_root: Path) -> None:
    with pytest.raises(ValueError, match="unresolved figure tokens"):
        render_figure_markdown(
            project_root,
            "sheaf_coverage_heatmap",
            variables={"sheaf_track_count": "30"},
        )


# WHY 300 s: this test re-derives the whole figure input surface (analysis, the
# pymdp rollout, then every registry figure). It measures 15-25 s warm on the
# development machine but exceeded the old 30 s bound on the hosted runner under
# `--cov=src`; 300 s matches the other artifact tests in this suite and still
# fails a genuine hang.
@pytest.mark.timeout(300)
@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_all_generators_write_png(project_root: Path) -> None:
    from analysis import run_analysis
    from manuscript.sheaf.coverage import emit_coverage_artifacts
    from simulation.si_runner import pymdp_available, run_and_persist

    run_analysis(project_root)
    if not pymdp_available():
        pytest.skip("pymdp not installed")
    run_and_persist(project_root)
    emit_coverage_artifacts(project_root)

    for figure_id in FIGURE_GENERATORS:
        path = run_figure(figure_id, project_root)
        assert path == figure_output_path(project_root, figure_id)
        _assert_png(path)


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_free_energy_grid_matches_ssot(project_root: Path) -> None:
    from analysis import run_analysis

    run_analysis(project_root)
    sweep_path = project_root / "output" / "data" / "parameter_sweep.csv"
    rows = list(csv.DictReader(sweep_path.open(newline="", encoding="utf-8")))
    grid = lambda_grid(load_hyperparameters())
    assert len(rows) == len(grid)


def test_free_energy_figure_distinguishes_exact_target_from_mean_field_gap() -> None:
    source = inspect.getsource(figure_free_energy_curve)
    assert "exact_values" in source
    assert "mean_field_gaps" in source
    assert "kl_divergence(q, mf_joint)" in source
    assert "ising_mutual_information" in source
    assert "Mean-field students pay the missing-coupling gap" in source
    assert "Free energy against entangled prior" not in source


# WHY 300 s: same re-derivation as test_all_generators_write_png (analysis, the
# pymdp rollout, every registry figure) and the same hosted-runner measurement;
# 300 s matches the other artifact tests in this suite.
@pytest.mark.timeout(300)
@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_generate_all_figures_complete(project_root: Path) -> None:
    from analysis import run_analysis
    from simulation.si_runner import pymdp_available, run_and_persist

    run_analysis(project_root)
    if not pymdp_available():
        pytest.skip("pymdp not installed")
    run_and_persist(project_root)

    paths = generate_all_figures(project_root)
    registry = load_figure_registry(project_root)
    expected_names = {spec.filename for spec in registry.values()}
    written_names = {path.name for path in paths if path.suffix == ".png"}
    assert expected_names.issubset(written_names)
    assert any(p.name == "sheaf_coverage_matrix.json" for p in paths)
    assert any(p.name == "figure_registry.json" for p in paths)


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_figure_registry_json_matches_yaml(project_root: Path) -> None:
    from visualizations.figure_registry import write_figure_registry_json

    registry = load_figure_registry(project_root)
    path = write_figure_registry_json(project_root)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert set(payload) == {f"fig:{figure_id}" for figure_id in registry}
    for figure_id, spec in registry.items():
        record = payload[f"fig:{figure_id}"]
        assert record["filename"] == spec.filename
        assert record["generated_by"] == f"visualizations.figures::{figure_id}"
        assert record["claims"]
        assert len(record["claims"]) == len(spec.claims)
        assert all(claim["id"] for claim in record["claims"])


@pytest.mark.requires_chain
@pytest.mark.timeout(300)
def test_figure_source_map_has_registry_parity_and_data_backing(project_root: Path) -> None:
    from roadmap_tracks.integration_audit import (
        _figure_source_rows_complete,
        build_figure_source_map,
        build_visualization_quality_audit,
    )

    registry = load_figure_registry(project_root)
    payload = build_figure_source_map(project_root)
    rows = payload.get("rows") or []
    rows_by_id = {row["figure_id"]: row for row in rows}

    assert payload["schema"] == "template_active_inference.figure_source_map.v1"
    assert set(rows_by_id) == set(registry)
    assert payload["registry_figure_ids"] == sorted(registry)
    assert payload["all_figures_mapped"] is True
    assert payload["all_figure_metadata_complete"] is True
    assert _figure_source_rows_complete(project_root, payload) is True

    for figure_id, spec in registry.items():
        row = rows_by_id[figure_id]
        assert row["label"] == f"fig:{figure_id}"
        assert row["output"] == f"output/figures/{spec.filename}"
        assert (project_root / row["output"]).is_file()
        assert row["generator"] == f"visualizations.figures::{figure_id}"
        assert row["caption"] == spec.caption
        assert row["alt"] == spec.alt
        assert row["width"] == spec.width
        assert row["metadata_complete"] is True
        assert row["image_width_px"] >= 400
        assert row["image_height_px"] >= 200
        assert row["variable_tokens"] == sorted(set(row["variable_tokens"]))
        assert row["caption_token_count"] >= 0
        assert row["alt_token_count"] >= 0
        assert row["sources"]
        assert row["source_fields"]
        assert row["source_field_count"] == len(row["source_fields"])
        assert row["validation_gates"]
        assert row["validation_gate_count"] == len(row["validation_gates"])
        assert spec.claims
        assert row["caption_claims"] == [claim.as_payload() for claim in spec.claims]
        assert row["caption_claim_count"] == len(spec.claims)
        assert row["caption_claims_source_bound"] is True
        assert row["caption_claim_terms_present"] is True
        assert row["caption_claim_scope_ok"] is True
        assert row["caption_claim_display_transform_ok"] is True
        assert row["caption_claims_ok"] is True
        assert row["source_paths_exist"] is True
        assert row["mapped"] is True
        assert set(row["source_path_status"]) == set(row["sources"])
        assert all((project_root / rel).exists() for rel in row["sources"])

    tmaze_row = rows_by_id["tmaze_schematic"]
    assert {
        "pymdp.yaml",
        "output/data/si_tmaze_summary.json",
        "output/data/si_tmaze_model_matrices.json",
    } <= set(tmaze_row["sources"])
    assert {
        "pymdp.yaml:planning_horizon",
        "pymdp.yaml:agent.si_policy_len",
        "output/data/si_tmaze_summary.json:$.planning_horizon",
        "output/data/si_tmaze_summary.json:$.policy_len",
        "output/data/si_tmaze_model_matrices.json:$.A_shapes",
        "output/data/si_tmaze_model_matrices.json:$.B_shapes",
        "output/data/si_tmaze_model_matrices.json:$.environment",
    } <= set(tmaze_row["source_fields"])
    assert {
        "validate_outputs.si_summary_schema",
        "validate_outputs.si_tmaze_model_matrices_schema",
        "test_figures.tmaze_schematic_uses_configured_horizon",
    } <= set(tmaze_row["validation_gates"])

    sequential_row = rows_by_id["sequential_shift_recovery"]
    assert sequential_row["sources"] == ["output/data/firstprinciples/sequential_shift.json"]
    assert {
        "$.train_visitation",
        "$.student_test_visitation_before",
        "$.student_test_visitation_after",
        "$.test_loss_before",
        "$.test_loss_after",
        "$.gap_closed",
    } <= set(sequential_row["source_fields"])
    assert "validate_outputs.firstprinciples_sequential_shift_schema" in sequential_row["validation_gates"]

    sequential_sensitivity_row = rows_by_id["sequential_shift_sensitivity"]
    assert sequential_sensitivity_row["sources"] == ["output/data/firstprinciples/sequential_shift_sensitivity.json"]
    assert {
        "$.rows[*].correction_fraction",
        "$.rows[*].test_loss",
        "$.rows[*].shift_mass",
        "$.rows[*].student_drift_visitation",
        "$.monotone_test_loss_decrease",
        "$.monotone_shift_mass_decrease",
    } <= set(sequential_sensitivity_row["source_fields"])
    assert (
        "validate_outputs.firstprinciples_sequential_shift_sensitivity_schema"
        in sequential_sensitivity_row["validation_gates"]
    )

    cover_row = rows_by_id["graphical_abstract"]
    assert "output/data/manuscript_variables.json" not in cover_row["sources"]
    assert {
        "docs/manuscript/sheaf/tracks.yaml:tracks",
        "output/data/firstprinciples/classroom.json:schema",
        "output/data/firstprinciples/energy_demo.json:schema",
        "output/data/firstprinciples/sequential_shift.json:schema",
        "output/data/validation_dependency_graph.json:producer_consumer_spine",
    } <= set(cover_row["source_fields"])

    reader_row = rows_by_id["opd_reader_map"]
    assert {
        "output/data/firstprinciples/correspondence_map.json",
        "output/data/firstprinciples/exposure_bias_demo.json",
        "output/data/firstprinciples/sequential_shift.json",
        "output/data/validation_dependency_graph.json",
    } <= set(reader_row["sources"])
    assert {
        "$.rows",
        "$.curves.off_policy",
        "$.student_test_visitation_after",
        "output/data/validation_dependency_graph.json:$.edges",
    } <= set(reader_row["source_fields"])
    assert "test_figures.opd_reader_map_is_intro_bound_and_source_backed" in reader_row["validation_gates"]

    situational_row = rows_by_id["opd_situational_awareness"]
    assert {
        "output/data/firstprinciples/correspondence_map.json",
        "output/data/firstprinciples/sequential_shift.json",
        "output/data/firstprinciples/classroom.json",
        "output/data/firstprinciples/energy_demo.json",
        "output/data/firstprinciples/opd_taxonomy.json",
        "output/data/validation_dependency_graph.json",
        "output/data/manuscript_variables.json",
    } <= set(situational_row["sources"])
    assert {
        "output/data/firstprinciples/correspondence_map.json:$.rows",
        "output/data/firstprinciples/sequential_shift.json:$.schema",
        "output/data/firstprinciples/classroom.json:$.schema",
        "output/data/firstprinciples/energy_demo.json:$.schema",
        "output/data/firstprinciples/opd_taxonomy.json:$.methods",
        "output/data/validation_dependency_graph.json:$.edges",
        "output/data/manuscript_variables.json:$.sheaf_track_count",
    } <= set(situational_row["source_fields"])
    assert (
        "test_figures.opd_situational_awareness_is_intro_bound_and_source_backed" in situational_row["validation_gates"]
    )

    quality = build_visualization_quality_audit(project_root)
    quality_rows = {row["figure_id"]: row for row in quality["rows"]}
    assert quality["schema"] == "template_active_inference.visualization_quality_audit.v1"
    assert set(quality_rows) == set(registry)
    assert quality["all_rows_ok"] is True
    assert quality["all_figures_readable"] is True
    assert quality["all_figures_nonblank"] is True
    assert quality["all_figures_source_bound"] is True
    assert quality["all_caption_claims_ok"] is True
    assert quality["all_scope_guards_present"] is True
    assert quality["all_caption_overclaims_free"] is True
    assert quality["all_claim_wording_ok"] is True
    assert quality["all_cover_quantitative_free"] is True
    assert quality["all_accessibility_metadata_ok"] is True
    assert quality["palette_contrast_ok"] is True
    assert quality["font_roles_ok"] is True
    assert quality["palette_contrast_report"]
    assert quality["font_role_report"]
    assert quality["no_unexpected_image_artifacts"] is True
    assert quality["unexpected_image_paths"] == []
    assert quality_rows["sequential_shift_sensitivity"]["scope_guard_required"] is True
    assert quality_rows["sequential_shift_sensitivity"]["scope_guard_present"] is True
    assert quality_rows["sequential_shift_sensitivity"]["caption_overclaim_free"] is True
    assert quality_rows["graphical_abstract"]["claim_wording_ok"] is True
    assert quality_rows["graphical_abstract"]["cover_quantitative_free"] is True
    assert quality_rows["graphical_abstract"]["accessibility_ok"] is True
    for row in quality_rows.values():
        assert row["caption_claim_count"] > 0
        assert row["caption_claims_source_bound"] is True
        assert row["caption_claim_terms_present"] is True
        assert row["caption_claim_scope_ok"] is True
        assert row["caption_claim_display_transform_ok"] is True
        assert row["caption_claims_ok"] is True


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_visualization_quality_audit_rejects_unregistered_image(project_root: Path) -> None:
    from PIL import Image
    from roadmap_tracks.integration_audit_artifacts import build_visualization_quality_audit

    extra = project_root / "output" / "figures" / "unregistered_quality_probe.png"
    try:
        extra.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (24, 24), "white").save(extra)
        quality = build_visualization_quality_audit(project_root)
        assert quality["all_rows_ok"] is False
        assert quality["no_unexpected_image_artifacts"] is False
        assert "output/figures/unregistered_quality_probe.png" in quality["unexpected_image_paths"]
    finally:
        extra.unlink(missing_ok=True)


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_figure_ising_mi_curve_dimensions(project_root: Path) -> None:
    from analysis import run_analysis

    run_analysis(project_root)
    source = inspect.getsource(figure_ising_mi_curve)
    assert 'label="exact recompute"' not in source
    assert "ax_main.plot(\n            lambdas,\n            empirical" not in source
    registry = load_figure_registry(project_root)
    figure_text = registry["ising_mi_curve"].alt + "\n" + registry["ising_mi_curve"].caption
    assert "solid and dashed" not in figure_text
    assert "dashed) for the symmetric Bernoulli-Ising toy" not in figure_text
    assert "recompute-minus-closed-form residuals" in figure_text
    path = figure_ising_mi_curve(project_root)
    _assert_png(path, min_width=600, min_height=250)


def test_interpretive_figures_expose_formula_signs_and_caveats(project_root: Path) -> None:
    registry = load_figure_registry(project_root)
    diversity_source = inspect.getsource(figure_diversity_tradeoff)
    divergence_source = inspect.getsource(figure_distillation_divergence_geometry)
    energy_source = inspect.getsource(figure_energy_decomposition)
    scholarship_source = inspect.getsource(figure_scholarship_source_map)
    sequential_source = inspect.getsource(figure_sequential_shift_recovery)
    sequential_sensitivity_source = inspect.getsource(figure_sequential_shift_sensitivity)

    assert "Pass@k = 1 - (1 - p)^k" in diversity_source
    assert "$Pass@k = 1-(1-p)^k$" in registry["diversity_tradeoff"].caption
    assert "not a universal KL law" in divergence_source
    assert "universal KL outcome" in registry["distillation_divergence_geometry"].caption
    assert "G = risk + ambiguity - value" in energy_source
    assert "G = risk + ambiguity = -(epistemic + pragmatic)" in registry["energy_decomposition"].caption
    assert "max_display_families = 12" in scholarship_source
    assert "print-condensed" in registry["scholarship_source_map"].caption
    assert "sequential_shift.json" in sequential_source
    assert "teacher-forced train" in sequential_source
    assert "deterministic finite sequential-shift witness" in registry["sequential_shift_recovery"].caption.lower()
    assert "not an empirical OPD benchmark" in registry["sequential_shift_recovery"].caption
    assert "sequential_shift_sensitivity.json" in sequential_sensitivity_source
    assert "Correction fraction" in sequential_sensitivity_source
    assert (
        "deterministic finite correction-dose sensitivity sweep"
        in registry["sequential_shift_sensitivity"].caption.lower()
    )
    assert "not an empirical OPD benchmark" in registry["sequential_shift_sensitivity"].caption
    assert "source-bound figure 1 mechanism map" in registry["opd_reader_map"].caption.lower()
    assert "validation dependency graph" in registry["opd_reader_map"].caption.lower()
    reader_source = inspect.getsource(figure_opd_reader_map)
    assert "first-read mechanism map" in reader_source.lower()
    assert "correspondence_map.json" in reader_source
    assert "validation_dependency_graph.json" in reader_source
    situational_source = inspect.getsource(figure_opd_situational_awareness)
    assert "situational-awareness atlas" in situational_source.lower()
    assert "opd_taxonomy.json" in situational_source
    assert "manuscript_variables.json" in situational_source
    assert "production-LLM benchmark" in registry["opd_situational_awareness"].caption
    assert "universal theorem" in registry["opd_situational_awareness"].caption


def test_dense_figures_disclose_readability_compression(project_root: Path) -> None:
    registry = load_figure_registry(project_root)
    taxonomy_source = inspect.getsource(figure_opd_taxonomy_landscape)
    gluing_source = inspect.getsource(figure_semantic_gluing_graph)

    assert "_taxonomy_label_offset" in taxonomy_source
    assert "arrowprops" in taxonomy_source
    assert 'bbox=dict(boxstyle="round,pad=0.14"' in taxonomy_source
    assert "right-side label key" in registry["opd_taxonomy_landscape"].caption
    dx, dy, ha = _taxonomy_label_offset(slot=1, cluster_count=3)
    assert dx < 0
    assert dy != 0
    assert ha == "right"

    assert "_compact_list_label" in gluing_source
    assert "max_items=2" in gluing_source
    assert "Long consumer lists are compacted" in gluing_source
    assert "`+N` counts" in registry["semantic_gluing_graph"].caption
    compacted = _compact_list_label(["gate_a", "gate_b", "gate_c"], width=30, max_items=2, more_word="bindings")
    assert compacted.endswith("+1 more bindings")


def test_figure_registry_rejects_formal_and_causal_overclaim_phrases(project_root: Path) -> None:
    registry = load_figure_registry(project_root)
    text = "\n".join(f"{spec.alt}\n{spec.caption}" for spec in registry.values())
    for forbidden in (
        "gap-free chain",
        "theory underwriting on-policy distillation here is not merely stated but compiled",
        "grounding the active-inference claims in measured causal dependence rather than correlation",
        "production-scale causal effects",
        "OPD = Active Inference",
        "On-Policy Distillation is Active Inference",
    ):
        assert forbidden not in text


def test_visualization_claim_wording_guard_rejects_cover_equality() -> None:
    from roadmap_tracks.integration_audit_artifacts import (
        _caption_claim_display_transform_ok,
        _caption_claim_scope_ok,
        _caption_claim_terms_present,
        _caption_claims_source_bound,
        _caption_overclaim_free,
        _cover_quantitative_free,
        _figure_claim_wording_ok,
    )

    assert not _caption_overclaim_free("OPD = Active Inference")
    assert not _figure_claim_wording_ok("graphical_abstract", "OPD = Active Inference")
    assert _figure_claim_wording_ok(
        "graphical_abstract",
        "Finite-model reading with a correspondence rather than a universal identity.",
    )
    assert not _cover_quantitative_free("graphical_abstract", "test loss 0.41 nats")
    assert not _cover_quantitative_free("graphical_abstract", "42 gates and teacher cue")
    assert _cover_quantitative_free(
        "graphical_abstract",
        "Finite-model reading schematic; quantitative evidence appears in body figures.",
    )
    assert _cover_quantitative_free("sequential_shift_recovery", "test loss 0.41 nats")

    claim = {
        "id": "probe",
        "claim_type": "local_deterministic",
        "caption_terms": ["finite toy"],
        "sources": ["output/data/probe.json"],
        "source_fields": ["$.rows"],
        "scope": "finite probe",
        "display_transform": "full",
    }
    assert _caption_claim_terms_present("This finite toy figure is source-bound.", [claim])
    assert not _caption_claim_terms_present("This figure is source-bound.", [claim])
    assert _caption_claims_source_bound([claim], ["output/data/probe.json"], ["$.rows", "$.ok"])
    assert not _caption_claims_source_bound([claim], ["output/data/probe.json"], ["$.ok"])
    # scope_ok now also enforces the id-names-its-figure convention, so give each
    # probe claim a figure-prefixed id and isolate the property under test.
    assert _caption_claim_scope_ok("sequential_shift_recovery", [{**claim, "id": "sequential_shift_recovery_x"}])
    bad_external = {**claim, "id": "sequential_shift_recovery_x", "claim_type": "external_context"}
    assert not _caption_claim_scope_ok("sequential_shift_recovery", [bad_external])
    assert _caption_claim_scope_ok(
        "graphical_abstract",
        [{**claim, "id": "graphical_abstract_x", "claim_type": "schematic", "display_transform": "schematic"}],
    )
    assert not _caption_claim_scope_ok(
        "policy_posterior_grid",
        [{**claim, "id": "policy_posterior_grid_x", "claim_type": "schematic", "display_transform": "schematic"}],
    )
    assert _caption_claim_display_transform_ok("Full rows are shown.", [claim])
    compacted_claim = {**claim, "display_transform": "compacted_subset"}
    assert _caption_claim_display_transform_ok("Compacted subset with omitted rows disclosed.", [compacted_claim])
    assert not _caption_claim_display_transform_ok("Compacted all source rows are shown.", [compacted_claim])
    assert not _caption_claim_display_transform_ok("Compacted subset with omitted rows disclosed.", [claim])

    # Fix A: a term must occur in authored prose, not merely inside a `{{token}}`
    # name that renders to a number after hydration.
    token_term = {**claim, "caption_terms": ["sweep_max_residual"]}
    assert not _caption_claim_terms_present("Residual is {{sweep_max_residual:.1e}} nats.", [token_term])
    grid_term = {**claim, "caption_terms": ["grid points"]}
    assert _caption_claim_terms_present("Across {{param_sweep_grid_points}} grid points.", [grid_term])

    # Fix C: completeness overclaims on a compressed figure are rejected in either
    # word order and across display verbs, not only "all rows shown".
    for overclaim in (
        "Compacted; all twelve rows are displayed.",
        "Compacted; every row is shown.",
        "Compacted view shows all rows.",
        "Aggregated panel renders each row.",
        "Compacted; all twelve source rows appear here.",
        "Compacted view visualizes the entire set of rows.",
        "Compacted panel; no rows are omitted.",
    ):
        assert not _caption_claim_display_transform_ok(overclaim, [compacted_claim])
    # positive disclosure: a row-dropping transform must affirmatively disclose it.
    assert not _caption_claim_display_transform_ok("A clean panel of the data.", [compacted_claim])
    assert _caption_claim_display_transform_ok("A compacted subset; remaining rows omitted.", [compacted_claim])
    # cross-sentence completeness overclaim (period-spanning windows) is caught even
    # with a disclosure token present.
    assert not _caption_claim_display_transform_ok(
        "Print-condensed overview. All rows. Displayed in the figure for completeness.", [compacted_claim]
    )
    # disclosure matching is word-boundary: "disaggregate" must not satisfy "aggregate".
    aggregate_claim = {**claim, "display_transform": "aggregate"}
    assert not _caption_claim_display_transform_ok("This disaggregate view summarizes the scene.", [aggregate_claim])
    assert _caption_claim_display_transform_ok("This aggregate view; long-tail rows collapsed.", [aggregate_claim])
    # word-boundary terms: an opposite-sense substring must not satisfy a term.
    assert not _caption_claim_terms_present("the unmeasured residual", [{**claim, "caption_terms": ["measured"]}])
    assert _caption_claim_terms_present("the measured residual", [{**claim, "caption_terms": ["measured"]}])

    # Fix B: empty or duplicate claim ids must not pass silently.
    assert not _caption_claim_scope_ok("policy_posterior_grid", [claim, dict(claim)])
    assert not _caption_claim_scope_ok("policy_posterior_grid", [{**claim, "id": ""}])

    # #3: a claim id must name its figure.
    assert not _caption_claim_scope_ok("policy_posterior_grid", [{**claim, "id": "some_other_figure_claim"}])
    assert _caption_claim_scope_ok("policy_posterior_grid", [{**claim, "id": "policy_posterior_grid_caption_claim"}])


@pytest.mark.requires_chain
def test_caption_claim_source_field_resolution(project_root: Path) -> None:
    # #1: a declared source_field must resolve to a present value in the artifact,
    # not merely be listed on the row. Covers the claim grammar: bare jsonpath,
    # bare-filename CSV column, and file-scoped/nested selectors.
    from roadmap_tracks.integration_audit_artifacts import (
        _caption_claim_fields_resolved,
        _source_field_resolves,
    )

    root = project_root
    # bare jsonpath against a row JSON source
    assert _source_field_resolves("$.rows", ["output/data/theorem_traceability_matrix.json"], root)
    assert _source_field_resolves("parameter_sweep.csv:closed_form_mi", ["output/data/parameter_sweep.csv"], root)
    assert not _source_field_resolves("parameter_sweep.csv:not_a_column", ["output/data/parameter_sweep.csv"], root)
    assert _source_field_resolves(
        "docs/manuscript/sheaf/tracks.yaml:tracks", ["docs/manuscript/sheaf/tracks.yaml"], root
    )
    assert not _source_field_resolves(
        "docs/manuscript/sheaf/tracks.yaml:track_registry", ["docs/manuscript/sheaf/tracks.yaml"], root
    )
    assert not _source_field_resolves("$.totally_made_up", ["output/data/parameter_sweep.csv"], root)

    # degenerate selectors bind nothing and must be rejected
    assert not _source_field_resolves("$.", ["output/data/parameter_sweep.csv"], root)
    assert not _source_field_resolves("$", ["output/data/parameter_sweep.csv"], root)
    # numeric jsonpath index resolves against a real list
    assert _source_field_resolves("$.rows[0]", ["output/data/theorem_traceability_matrix.json"], root)

    good = {
        "id": "ising_mi_curve_caption_claim",
        "source_fields": ["parameter_sweep.csv:closed_form_mi"],
    }
    bad = {"id": "ising_mi_curve_caption_claim", "source_fields": ["$.not_present_anywhere"]}
    assert _caption_claim_fields_resolved([good], ["output/data/parameter_sweep.csv"], root)
    assert not _caption_claim_fields_resolved([bad], ["output/data/parameter_sweep.csv"], root)

    # A claim field resolves against the claim's OWN sources, not the row-wide set:
    # a field present only in a sibling source the claim does not cite is rejected.
    leak = {
        "id": "ising_mi_curve_caption_claim",
        "sources": ["output/data/parameter_sweep.csv"],
        "source_fields": ["$.rows"],
    }
    two_sources = ["output/data/parameter_sweep.csv", "output/data/theorem_traceability_matrix.json"]
    assert not _caption_claim_fields_resolved([leak], two_sources, root)
    honest = {**leak, "sources": ["output/data/theorem_traceability_matrix.json"]}
    assert _caption_claim_fields_resolved([honest], ["output/data/theorem_traceability_matrix.json"], root)


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_figure_sheaf_layers_overview_dimensions(project_root: Path) -> None:
    from manuscript.sheaf.coverage import emit_coverage_artifacts

    emit_coverage_artifacts(project_root)
    payload = coverage_heatmap_payload(project_root)
    assert payload is not None
    path = figure_sheaf_layers_overview(project_root)
    assert path is not None
    _assert_png(path, min_width=900, min_height=500)


@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_graphical_abstract_is_cover_quality_near_square_png(project_root: Path) -> None:
    path = run_figure("graphical_abstract", project_root)

    assert path.name == "graphical_abstract.png"
    _assert_png(path, min_width=1350, min_height=1350)
    _assert_nonblank_png(path)
    with Image.open(path) as img:
        width, height = img.size
    aspect_ratio = width / height
    assert 0.92 <= aspect_ratio <= 1.08


@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_graphical_abstract_uses_full_bleed_cover_background(project_root: Path) -> None:
    path = run_figure("graphical_abstract", project_root)

    with Image.open(path) as img:
        rgb = img.convert("RGB")
        width, height = rgb.size
        sampled_corners = [
            rgb.getpixel((20, 20)),
            rgb.getpixel((width - 21, 20)),
            rgb.getpixel((20, height - 21)),
            rgb.getpixel((width - 21, height - 21)),
        ]

    assert all(pixel != (255, 255, 255) for pixel in sampled_corners)


def test_graphical_abstract_represents_artifact_validation_spine(project_root: Path) -> None:
    source = (project_root / "src" / "visualizations" / "figures_abstract.py").read_text(encoding="utf-8")
    registry = load_figure_registry(project_root)
    metadata = registry["graphical_abstract"].alt + "\n" + registry["graphical_abstract"].caption
    assert "On-Policy Distillation as Active Inference" in source
    assert "Validation spine" in source
    assert "finite variational-model reading" in source
    assert "student observations close the loop" in source
    assert "reverse-KL loss as VFE" in source
    assert "EFE: planning-side action selection" in source
    assert "correspondence, not universal identity" in source
    assert "body figures and tables" in metadata
    assert "manuscript_variables" not in source
    assert "proof_extraction_theorem_count" not in source
    assert "_json_or_empty" not in source
    combined = source + "\n" + metadata
    for forbidden in ("Empirical", "Qwen", "AIME", "GPU-hours"):
        assert forbidden not in combined
    for metric in (
        " nats",
        "cue observed",
        "teacher cue",
        "policy entropy drop",
        "mean reverse KL",
        "test loss",
        "train loss",
        "RMSE",
        "gap nats",
    ):
        assert metric not in combined
    for stale in ("OPD = Active Inference", "= free energy", "universal identity."):
        assert stale not in source
    for stale_title in ("A Finite-Model Active-Inference Reading", "of On-Policy Distillation"):
        assert stale_title not in source


@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_opd_reader_map_is_intro_bound_and_source_backed(project_root: Path) -> None:
    from visualizations.figure_registry import load_section_figures, render_section_figures

    manifest = (project_root / "docs" / "manuscript" / "sheaf" / "manifest.yaml").read_text(encoding="utf-8")
    assert "intro_motivation" in manifest
    assert "docs/manuscript/sections/imrad/intro_motivation/visualization.md" in manifest
    refs = load_section_figures(project_root).get("intro_motivation", ())
    assert [ref.figure_id for ref in refs] == ["opd_reader_map"]
    rendered = render_section_figures(project_root, "intro_motivation")
    assert "opd_reader_map.png" in rendered
    assert "#fig:opd_reader_map" in rendered
    path = run_figure("opd_reader_map", project_root)
    assert path.name == "opd_reader_map.png"
    _assert_png(path, min_width=900, min_height=450)
    _assert_nonblank_png(path)

    registry = load_figure_registry(project_root)
    metadata = registry["opd_reader_map"].alt + "\n" + registry["opd_reader_map"].caption
    assert "source-bound" in metadata.lower()
    assert "finite" in metadata.lower()
    assert "OPD = Active Inference" not in metadata
    assert "On-Policy Distillation is Active Inference" not in metadata


@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_opd_situational_awareness_is_intro_bound_and_source_backed(project_root: Path) -> None:
    from visualizations.figure_registry import load_section_figures, render_section_figures

    refs = load_section_figures(project_root).get("intro_contributions", ())
    assert [ref.figure_id for ref in refs[:2]] == ["opd_situational_awareness", "correspondence_map"]
    rendered = render_section_figures(project_root, "intro_contributions")
    assert "opd_situational_awareness.png" in rendered
    assert "#fig:opd_situational_awareness" in rendered
    path = run_figure("opd_situational_awareness", project_root)
    assert path.name == "opd_situational_awareness.png"
    _assert_png(path, min_width=900, min_height=450)
    _assert_nonblank_png(path)

    registry = load_figure_registry(project_root)
    metadata = registry["opd_situational_awareness"].alt + "\n" + registry["opd_situational_awareness"].caption
    assert "situational-awareness" in metadata.lower()
    assert "source-bound" in metadata.lower()
    assert "non-claims" in metadata.lower()
    assert "production-LLM benchmark" in metadata
    assert "OPD = Active Inference" not in metadata
    assert "On-Policy Distillation is Active Inference" not in metadata


def test_tmaze_schematic_uses_configured_horizon(project_root: Path) -> None:
    from simulation.pymdp_config import load_pymdp_config
    from simulation.tmaze_model import spec_from_config

    source = (project_root / "src" / "visualizations" / "figures_diagrams.py").read_text(encoding="utf-8")
    assert "TMazeSpec()" not in source
    assert "load_pymdp_config(root)" in source
    assert "spec_from_config(config)" in source

    config = load_pymdp_config(project_root)
    spec = spec_from_config(config)
    assert spec.planning_horizon == config.planning_horizon
    assert spec.policy_len == config.policy_len


@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_si_tmaze_model_matrices_figure_is_registered_and_nonblank(project_root: Path) -> None:
    from simulation.si_runner import pymdp_available, run_and_persist

    if not pymdp_available():
        pytest.skip("pymdp not installed")
    run_and_persist(project_root)
    registry = load_figure_registry(project_root)
    assert "si_tmaze_model_matrices" in registry
    path = run_figure("si_tmaze_model_matrices", project_root)
    assert path.name == "si_tmaze_model_matrices.png"
    _assert_png(path, min_width=800, min_height=450)
    _assert_nonblank_png(path)


def test_appendix_formalism_uses_registry_tokens(project_root: Path) -> None:
    path = project_root / "docs" / "manuscript" / "sections" / "imrad" / "appendix_full_sheaf" / "formalism.md"
    text = path.read_text(encoding="utf-8")
    assert "{{appendix_sheaf_track_count}}" in text
    assert re.search(r"\|\s*\\mathcal\{T\}_\{.*full.*\}\s*\|\s*=\s*9", text) is None


def test_coverage_page_section_figures_registered(project_root: Path) -> None:
    from visualizations.figure_registry import load_section_figures

    refs = load_section_figures(project_root).get("coverage_page", ())
    assert refs and refs[0].figure_id == "sheaf_coverage_heatmap"
    assert refs[0].number is None
    # pandoc-crossref owns numbering: no hand-written caption prefix is emitted.
    assert refs[0].caption_prefix == ""


@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_figure_sheaf_coverage_heatmap_dimensions(project_root: Path) -> None:
    from manuscript.sheaf.coverage import emit_coverage_artifacts
    from visualizations.figures_sheaf import figure_sheaf_coverage_heatmap

    emit_coverage_artifacts(project_root)
    path = figure_sheaf_coverage_heatmap(project_root)
    assert path is not None
    _assert_png(path, min_width=700, min_height=400)


def test_coverage_heatmap_payload_none_without_sections(tmp_path: Path) -> None:
    assert coverage_heatmap_payload(tmp_path) is None
