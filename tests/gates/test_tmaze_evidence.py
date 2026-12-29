"""Simulation and output gates must reject damaged evidence on disk."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from gates.output_checks import validate_outputs, validate_outputs_selected_strict
from simulation.invariants import (
    build_merged_invariants_payload,
    inv_model_matrices_full_tmaze,
    write_simulation_invariants,
)
from simulation.tmaze_model import _normalization_checks


@pytest.fixture
def tmaze_data(tmp_path: Path) -> Path:
    """A minimal trace with all simulation invariant witnesses present."""
    data = tmp_path / "output" / "data"
    data.mkdir(parents=True)
    summary = {
        "schema": "template_active_inference.si_tmaze_summary.v2",
        "config": {"policy_len": 1},
        "policy_len": 1,
        "steps": 2,
        "rollout_timestep_count": 3,
        "actions": [4, 1, 1],
        "mean_belief_entropy": 0.46,
        "planner": "sophisticated_inference",
        "profile": "full_tmaze_sophisticated_inference",
        "tree_available": True,
        "goal_reached": True,
        "observations_by_modality": {"location": [0, 4, 1], "outcome": [0, 0, 1], "cue": [0, 0, 0]},
        "q_pi_by_step": [[0.2] * 5] * 3,
        "action_probabilities": [{"move_to_middle": 1.0}, {"move_to_left": 1.0}, {"move_to_left": 1.0}],
    }
    trace = {"steps": [{"q_pi_normalized": True, "q_pi": row} for row in summary["q_pi_by_step"]]}
    shapes = {"A": [[5, 5], [3, 5, 2], [3, 5, 2]], "B": [[5, 5, 5], [2, 2, 1]], "D": [[5], [2]]}
    matrices = {
        "schema": "template_active_inference.si_tmaze_model_matrices.v1",
        "dependencies": {"A": [[0], [0, 1], [0, 1]], "B": [[0], [1]]},
        **{f"{name}_shapes": factors for name, factors in shapes.items()},
        "normalization_checks": [
            row
            for name, factors in shapes.items()
            for row in _normalization_checks(name, [np.full(shape, 1 / shape[0]) for shape in factors])
        ],
    }
    for stem, payload in (("summary", summary), ("trace", trace), ("model_matrices", matrices)):
        (data / f"si_tmaze_{stem}.json").write_text(json.dumps(payload), encoding="utf-8")
    return data


def _assert_report(root: Path, invariant: str, passed: bool) -> None:
    persisted = json.loads(write_simulation_invariants(root).read_text(encoding="utf-8"))
    merged = build_merged_invariants_payload(root, analytical_results={"example": True})
    assert persisted["invariants"][invariant] is merged["simulation"][invariant] is passed
    assert persisted["all_pass"] is merged["all_pass"] is passed


@pytest.mark.parametrize("damage", ["absent", "empty", "partial", "duplicate", "invalid", "failed", "shape", "range"])
def test_matrix_evidence_required(tmp_path: Path, tmaze_data: Path, damage: str) -> None:
    path = tmaze_data / "si_tmaze_model_matrices.json"
    matrices = json.loads(path.read_text(encoding="utf-8"))
    key = "si_tmaze_model_matrices_schema"
    assert validate_outputs_selected_strict(tmp_path, {key}) == {key: True}
    _assert_report(tmp_path, "model_matrices_full_tmaze", True)
    rows = matrices["normalization_checks"]
    if damage == "absent":
        del matrices["normalization_checks"]
    elif damage == "empty":
        rows.clear()
    elif damage == "partial":
        rows.pop()
    elif damage == "duplicate":
        rows[-1] = rows[0]
    elif damage == "invalid":
        rows[0] = None
    elif damage == "failed":
        rows[0]["normalized"] = False
    elif damage == "shape":
        rows[0]["shape"] = [99]
    elif damage == "range":
        rows[0]["axis0_sum_min"] = 0.8
    path.write_text(json.dumps(matrices), encoding="utf-8")
    assert inv_model_matrices_full_tmaze(tmp_path) is False
    assert validate_outputs(tmp_path, only={key}) == {key: False}
    _assert_report(tmp_path, "model_matrices_full_tmaze", False)


@pytest.mark.parametrize(
    "missing,invariant",
    [
        ("rollout_timestep_count", "actions_length_matches_steps"),
        ("policy_len", "policy_len_matches_config"),
        ("config", "policy_len_matches_config"),
    ],
)
def test_missing_summary_evidence_invalidates_both_reports(
    tmp_path: Path, tmaze_data: Path, missing: str, invariant: str
) -> None:
    path = tmaze_data / "si_tmaze_summary.json"
    summary = json.loads(path.read_text(encoding="utf-8"))
    key = "si_summary_schema"
    assert validate_outputs_selected_strict(tmp_path, {key}) == {key: True}
    _assert_report(tmp_path, invariant, True)
    del summary[missing]
    path.write_text(json.dumps(summary), encoding="utf-8")
    assert validate_outputs(tmp_path, only={key}) == {key: False}
    _assert_report(tmp_path, invariant, False)


def _write_registries(tmp_path: Path) -> None:
    """Other full checks need readable registries to evaluate their missing evidence."""
    for name, content in {
        "docs/manuscript/sheaf/manifest.yaml": "sections: []",
        "docs/manuscript/sheaf/tracks.yaml": "tracks: []",
        "figures.yaml": "figures: {example: {}}",
        "tracks.yaml": "tracks: []",
    }.items():
        registry = tmp_path / name
        registry.parent.mkdir(parents=True, exist_ok=True)
        registry.write_text(content, encoding="utf-8")


def test_bridge_vectors_agree_in_selected_and_full_gates(tmp_path: Path) -> None:
    from firstprinciples.si_bridge import build_payload

    _write_registries(tmp_path)
    key = "firstprinciples_si_bridge_schema"
    data = tmp_path / "output" / "data"
    path = data / "firstprinciples" / "si_bridge_demo.json"
    path.parent.mkdir(parents=True)
    assert validate_outputs_selected_strict(tmp_path, {key}) == {key: False}
    summary = {"config": {"environment": {"cue_validity": 0.95}}}
    (data / "si_tmaze_summary.json").write_text(json.dumps(summary), encoding="utf-8")
    # A small measurement difference at just one step makes error order observable.
    cue_entropy = -0.95 * math.log(0.95) - 0.05 * math.log(0.05)
    steps = [
        {
            "observation_names_by_modality": {"location": location},
            "observations_by_modality": {"cue": cue, "outcome": outcome},
            "belief_entropy": entropy,
        }
        for location, cue, outcome, entropy in (
            ("center", 0, 0, math.log(2) - 2e-8),
            ("cue_location", 1, 0, cue_entropy),
            ("left_arm", 0, 2, 0.0),
        )
    ]
    (data / "si_tmaze_trace.json").write_text(json.dumps({"steps": steps}), encoding="utf-8")
    payload = build_payload(tmp_path)
    errors = payload["per_step_abs_error"]
    assert payload["ok"] is True and max(errors) == errors[0] > errors[-1]
    for candidate, expected in (
        (payload, True),
        ({**payload, "analytical_entropy_by_step": [0.1] * len(steps)}, False),
        ({**payload, "per_step_abs_error": errors[::-1]}, False),
    ):
        path.write_text(json.dumps(candidate, allow_nan=False), encoding="utf-8")
        assert validate_outputs_selected_strict(tmp_path, {key}) == {key: expected}
        assert validate_outputs(tmp_path)[key] is expected


def test_malformed_policy_evidence_fails_selected_and_full_gates(tmp_path: Path, tmaze_data: Path) -> None:
    from firstprinciples.active_selection import build_payload

    _write_registries(tmp_path)
    key = "firstprinciples_active_selection_schema"
    path = tmaze_data / "firstprinciples/active_selection_demo.json"
    path.parent.mkdir(exist_ok=True)
    for damage in (None, "infinite", "nan", "precision", "probability", "selection", "validity"):
        payload = build_payload()
        if damage == "infinite":
            for policy in payload["policies"]:
                policy["efe"] = float("inf")
        elif damage == "nan":
            payload["policies"][1]["efe"] = float("nan")
        elif damage == "precision":
            payload["precision_sweep"][1]["gamma"] = None
        elif damage == "probability":
            payload["precision_sweep"][1]["q_cue"] = float("nan")
        elif damage == "selection":
            payload["efe_selected_policy"] = "commit_left"
        elif damage == "validity":
            del payload["validity_sweep"][2]["cue_validity"]
        path.write_text(json.dumps(payload), encoding="utf-8")
        assert validate_outputs_selected_strict(tmp_path, {key}) == {key: damage is None}
        assert validate_outputs(tmp_path)[key] is (damage is None)


def test_full_validator_rejects_incomplete_tmaze_artifacts(tmp_path: Path, tmaze_data: Path) -> None:
    _write_registries(tmp_path)
    matrices_path = tmaze_data / "si_tmaze_model_matrices.json"
    summary_path = tmaze_data / "si_tmaze_summary.json"
    matrices = json.loads(matrices_path.read_text(encoding="utf-8"))
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    keys = ("si_tmaze_model_matrices_schema", "si_summary_schema", "si_trace_present")
    baseline = validate_outputs(tmp_path)
    assert all(baseline[key] is True for key in keys)

    matrices["normalization_checks"] = []
    matrices_path.write_text(json.dumps(matrices), encoding="utf-8")
    del summary["policy_len"]
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    empty = validate_outputs(tmp_path)
    assert [empty[key] for key in keys] == [False, False, True]

    del matrices["normalization_checks"]
    matrices_path.write_text(json.dumps(matrices), encoding="utf-8")
    del summary["rollout_timestep_count"]
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    missing = validate_outputs(tmp_path)
    assert all(missing[key] is False for key in keys)
