"""Tests for the analytical <-> pymdp SI bridge (observable + quantitative)."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import pytest

from firstprinciples import si_bridge


@pytest.mark.requires_chain
def test_cue_before_arm_and_entropy_collapse(project_root: Path) -> None:
    p = si_bridge.build_payload(project_root)
    assert p["cue_before_arm"] is True
    assert p["cue_step"] < p["first_arm_step"]
    assert p["entropy_collapses_at_cue"] is True


@pytest.mark.requires_chain
def test_quantitative_match_to_si_post_cue_entropy(project_root: Path) -> None:
    # The headline: analytical residual == pymdp post-cue belief entropy to <1e-6.
    p = si_bridge.build_payload(project_root)
    assert p["quantitative_match"] is True
    assert p["residual_entropy_match_abs"] < 1e-6
    assert p["efe_selects_cue_at_validity"] is True


@pytest.mark.requires_chain
def test_match_is_validity_specific_and_blinded_control_bites(project_root: Path) -> None:
    p = si_bridge.build_payload(project_root)
    assert p["match_is_validity_specific"] is True  # wrong validities do NOT match
    assert p["blinded_control_bites"] is True


def test_analytical_residual_tracks_validity() -> None:
    # closed-form residual falls as the cue sharpens (reuses active_selection)
    assert si_bridge.analytical_residual_at_validity(0.5) > si_bridge.analytical_residual_at_validity(0.95)
    assert si_bridge.analytical_residual_at_validity(1.0) < 1e-9


@pytest.mark.requires_chain
def test_per_step_trajectory_matches_pymdp(project_root: Path) -> None:
    # The analytical running-Bayesian belief entropy predicts the pymdp SI agent's
    # entropy at EVERY step, not just post-cue.
    p = si_bridge.build_payload(project_root)
    assert p["trajectory_match"] is True
    assert p["max_trajectory_error_abs"] < 1e-6
    assert len(p["analytical_entropy_by_step"]) == len(p["belief_entropy_by_step"])
    assert p["monotone_collapse_measured"] is True and p["monotone_collapse_predicted"] is True


@pytest.mark.requires_chain
def test_trajectory_controls_bite(project_root: Path) -> None:
    p = si_bridge.build_payload(project_root)
    assert p["wrong_validity_breaks_trajectory"] is True  # wrong cue validity
    assert p["shuffled_order_breaks_trajectory"] is True  # reversed observation order


@pytest.mark.requires_chain
def test_stored_trajectory_must_match_reconstruction(project_root: Path) -> None:
    p = si_bridge.build_payload(project_root)
    assert si_bridge.validate_payload(p) == []
    for name in ("analytical_entropy_by_step", "per_step_abs_error"):
        tampered = {**p, name: [0.1] * len(p["belief_entropy_by_step"])}
        assert si_bridge.validate_payload(tampered) == [f"stored {name} disagrees with observations"]
    tampered_obs = copy.deepcopy(p)
    tampered_obs["cue_obs_by_step"] = [0] * len(p["cue_obs_by_step"])  # remove the cue
    assert si_bridge.validate_payload(tampered_obs)


def test_analytical_entropy_trajectory_shape() -> None:
    # flat -> cue -> reward: ln2, H([0.9,0.1]), 0
    traj = si_bridge.analytical_entropy_trajectory([0, 1, 0], [0, 0, 1], 0.9)
    assert traj[0] == pytest.approx(math.log(2), abs=1e-9)
    assert traj[1] == pytest.approx(-0.9 * math.log(0.9) - 0.1 * math.log(0.1), abs=1e-9)
    assert traj[2] == pytest.approx(0.0, abs=1e-12)


def test_punishment_resolves_latent_without_arm_names() -> None:
    traj = si_bridge.analytical_entropy_trajectory([0, 0, 1], [0, 2, 0], 0.95)
    assert traj == pytest.approx([math.log(2), 0.0, 0.0])


@pytest.mark.parametrize("reward,outcome", [(1.0, 2), (0.8, 1), (0.8, 2)])
def test_bridge_rederives_entropy_and_checks_arm(tmp_path: Path, reward: float, outcome: int) -> None:
    data = tmp_path / "output" / "data"
    data.mkdir(parents=True)
    env = {
        "cue_validity": 0.95,
        "reward_probability": reward,
        "punishment_probability": 1.0,
        "dependent_outcomes": True,
    }
    (data / "si_tmaze_summary.json").write_text(json.dumps({"config": {"environment": env}}), encoding="utf-8")
    cue_entropy = -0.95 * math.log(0.95) - 0.05 * math.log(0.05)
    # Prior odds 19:1 from the cue. Noisy reward multiplies by 4,
    # noisy punishment divides by 4 and increases posterior entropy.
    posterior = (76 / 77, 1 / 77) if outcome == 1 else (19 / 23, 4 / 23)
    final_entropy = 0.0 if reward == 1.0 else -sum(p * math.log(p) for p in posterior)
    steps = [
        {
            "observation_names_by_modality": {"location": loc},
            "observations_by_modality": {"cue": cue, "outcome": outcome},
            "belief_entropy": entropy,
        }
        for loc, cue, outcome, entropy in [
            ("center", 0, 0, math.log(2)),
            ("cue_location", 1, 0, cue_entropy),
            ("center", 0, 0, cue_entropy),
            ("middle", 0, 0, cue_entropy),
            ("left_arm", 0, outcome, final_entropy),
        ]
    ]
    (data / "si_tmaze_trace.json").write_text(json.dumps({"steps": steps}), encoding="utf-8")
    payload = si_bridge.build_payload(tmp_path)
    assert payload["trajectory_match"] is payload["wrong_validity_breaks_trajectory"] is payload["ok"] is True
    assert si_bridge.validate_payload(json.loads(json.dumps(payload, allow_nan=False))) == []
    assert payload["analytical_entropy_by_step"][-1] == pytest.approx(final_entropy, abs=1e-12)
    assert payload["monotone_collapse_measured"] is (final_entropy <= cue_entropy)
    assert payload["monotone_collapse_predicted"] is (final_entropy <= cue_entropy)
    for name in ("analytical_entropy_by_step", "per_step_abs_error"):
        vector = payload[name]
        missing = {key: value for key, value in payload.items() if key != name}
        assert any(name in issue for issue in si_bridge.validate_payload(missing))
        for bad in (None, [], vector[:-1], [*vector, 0.0]):
            assert any(name in issue for issue in si_bridge.validate_payload({**payload, name: bad}))
        for value in (None, False, "0", float("nan"), float("inf"), 10**400, -1e-14):
            damaged = {**payload, name: [*vector[:-1], value]}
            assert any(name in issue for issue in si_bridge.validate_payload(damaged))
    for name in (
        "cue_before_arm", "entropy_collapses_at_cue", "quantitative_match", "efe_selects_cue_at_validity",
        "blinded_control_bites", "match_is_validity_specific", "trajectory_match", "monotone_collapse_measured",
        "monotone_collapse_predicted", "wrong_validity_breaks_trajectory", "shuffled_order_breaks_trajectory", "ok",
    ):
        assert si_bridge.validate_payload({**payload, name: not payload[name]}), name
    for name in ("wrong_validity_trajectory_max_error", "blinded_efe_residual_margin", "max_trajectory_error_abs"):
        assert si_bridge.validate_payload({**payload, name: 99.0})
    assert si_bridge.validate_payload({**payload, "cue_obs_by_step": [1, 1, 0, 0, 0]})
    unknown = ["unknown", *payload["realized_location_sequence"][1:]]
    assert si_bridge.validate_payload({**payload, "realized_location_sequence": unknown})
    assert ("outcome_model" in payload) is (reward != 1.0)
    if reward != 1.0:
        assert si_bridge.validate_payload({k: v for k, v in payload.items() if k != "outcome_model"})
    else:
        # Within the trajectory tolerance, but inconsistent with deterministic collapse.
        steps[2]["belief_entropy"] += 1e-7
        (data / "si_tmaze_trace.json").write_text(json.dumps({"steps": steps}), encoding="utf-8")
        rising = si_bridge.build_payload(tmp_path)
        assert rising["trajectory_match"] and not rising["monotone_collapse_measured"] and not rising["ok"]
        assert si_bridge.validate_payload({**rising, "ok": True})
    assert si_bridge.validate_payload({**payload, "outcome_obs_by_step": [0] * len(steps)})
    assert si_bridge.validate_payload({**payload, "outcome_obs_by_step": [None] * len(steps)})
    assert si_bridge.validate_payload({**payload, "belief_entropy_by_step": [float("nan")] * len(steps)})
    payload["realized_location_sequence"][-1] = "middle"
    assert si_bridge.validate_payload(payload)


@pytest.mark.parametrize(
    "location,cue,outcome",
    [("unknown", 0, 0), ("center", 1, 0), ("middle", 2, 0), ("left_arm", 1, 1), ("cue_location", 0, 0)],
)
def test_impossible_location_and_cue_pairs_are_rejected(location, cue, outcome) -> None:
    with pytest.raises(ValueError, match="TMaze"):
        si_bridge.analytical_entropy_trajectory([cue], [outcome], 0.95, [location])


@pytest.mark.requires_pymdp
@pytest.mark.parametrize("dependent,reward,punishment", [(True, 1.0, 1.0), (True, 0.8, 1.0), (False, 0.8, 0.4)])
def test_arm_updates_match_pymdp_likelihoods(dependent: bool, reward: float, punishment: float) -> None:
    import numpy as np

    from simulation.pymdp_config import EnvironmentConfig, PymdpConfig
    from simulation.tmaze_model import build_tmaze_environment

    env = {"reward_probability": reward, "punishment_probability": punishment, "dependent_outcomes": dependent}
    model = build_tmaze_environment(PymdpConfig(environment=EnvironmentConfig(**env)))
    for arm, name in [(1, "left_arm"), (2, "right_arm")]:
        for outcome in (0, 1, 2):
            joint = np.array([0.9, 0.1]) * np.asarray(model.A[1][outcome, arm, :])
            if joint.sum() == 0:
                with pytest.raises(ValueError, match="zero probability"):
                    si_bridge.analytical_entropy_trajectory([0], [outcome], 0.9, [name], environment=env)
                continue
            post = joint / joint.sum()
            expected = -sum(p * math.log(p) for p in post if p > 0)
            traj = si_bridge.analytical_entropy_trajectory(
                [1, 0], [0, outcome], 0.9, ["cue_location", name], environment=env
            )
            assert traj[-1] == pytest.approx(expected, abs=1e-7)


def test_repeated_outcomes_must_agree_on_reward_location() -> None:
    with pytest.raises(ValueError, match="same length"):
        si_bridge.analytical_entropy_trajectory([], [], 0.9, ["left_arm"])
    assert si_bridge.analytical_entropy_trajectory([0, 0], [2, 1], 0.9, ["left_arm", "right_arm"]) == [0, 0]
    with pytest.raises(ValueError, match="zero probability"):
        si_bridge.analytical_entropy_trajectory([0, 0], [2, 1], 0.9, ["left_arm", "left_arm"])


@pytest.mark.requires_chain
def test_validate_payload_accepts_honest_and_catches_lie(project_root: Path) -> None:
    p = si_bridge.build_payload(project_root)
    assert si_bridge.validate_payload(p) == []
    bad = copy.deepcopy(p)
    # move the cue after the arm in the stored sequence -> re-derivation must catch
    bad["realized_location_sequence"] = ["center", "left_arm", "cue_location"]
    bad["cue_step"] = 2
    assert si_bridge.validate_payload(bad)
