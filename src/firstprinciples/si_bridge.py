"""Analytical <-> pymdp bridge: the active-selection result predicts the SI agent.

This is the unification between the closed-form active-selection result
(:mod:`firstprinciples.active_selection`) and the project's existing pymdp
sophisticated-inference (SI) T-maze simulation. It makes a QUANTITATIVE, not merely
ordinal, prediction and checks it against the committed SI trace artifacts.

Honest scope (the prototype confirmed pymdp does not expose internal EFE terms, so
an internal-EFE bridge is impossible): the claim is bound to OBSERVABLES of the SI
run -- the realized location sequence and the belief entropy -- never to pymdp's
internal expected-free-energy values.

Three bound claims, all read from ``output/data/si_tmaze_{trace,summary}.json``:

1. **Behavioural:** the SI agent visits the cue location BEFORE any arm (epistemic
   action precedes the pragmatic one), and its belief entropy collapses at the cue
   observation.
2. **Quantitative:** the analytical residual ``E_o[H(r|o)]`` at the environment's
   own cue validity equals the SI agent's post-cue belief entropy to < 1e-6. The
   cue validity is read from the summary (source of truth), never hardcoded.
3. **Selection:** with the cue set to the environment's validity, the analytical
   EFE menu still selects the cue.

Negative controls: (a) a blinded cue (validity 0.5) flips the EFE selection to an
arm and re-opens the analytical residual; (b) validity-specificity -- the analytical
residual at the WRONG validity (0.5 or 1.0) does NOT match the SI post-cue entropy,
so the match is a real prediction bound to the environment, not a coincidence.

The analytical quantities come from :mod:`firstprinciples.active_selection` (no new
EFE/entropy definitions). Reads committed artifacts only; runs no pymdp.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from analytical.free_energy import shannon_entropy

from . import active_selection as asel

SCHEMA = "firstprinciples.si_bridge_demo.v1"

_TRACE = ("output", "data", "si_tmaze_trace.json")
_SUMMARY = ("output", "data", "si_tmaze_summary.json")
_ARM_LOCATIONS = {"left_arm", "right_arm"}
_LOCATIONS = _ARM_LOCATIONS | {"center", "middle", "cue_location"}
_MATCH_TOL = 1e-6
_MISMATCH_MARGIN = 1e-2

__all__ = [
    "analytical_residual_at_validity",
    "efe_menu_selects_cue",
    "analytical_entropy_trajectory",
    "build_payload",
    "validate_payload",
]


_DETERMINISTIC_OUTCOMES = {"reward_probability": 1.0, "punishment_probability": 1.0, "dependent_outcomes": True}


def _number(value: object) -> float:
    """Read a finite numeric observation without coercing strings or booleans."""
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("expected a finite number")
    return float(value)


def _requires_monotone(cues: list[int], outcomes: list[int], model: dict) -> bool:
    """Only the canonical single cue followed by a resolving arm guarantees a drop."""
    deterministic = model["reward_probability"] == 1 and (
        model["dependent_outcomes"] or model["punishment_probability"] == 1
    )
    return deterministic and sum(bool(cue) for cue in cues) == 1 and any(outcomes)


def analytical_entropy_trajectory(
    cue_obs: list[int],
    outcome_obs: list[int],
    validity: float,
    locations: list[str] | None = None,
    *,
    environment: dict | None = None,
) -> list[float]:
    """Predict reward-location entropy from the observed cues and arm outcomes.

    The original three-argument form assumes deterministic outcomes. Either
    reward or punishment then resolves the latent, even without the arm name.
    With locations, condition on the full TMaze outcome likelihood, including
    noisy outcomes when configured in the summary's environment.
    """
    return _trajectory(cue_obs, outcome_obs, validity, locations, environment)


def _trajectory(
    cue_obs: list[int],
    outcome_obs: list[int],
    validity: float,
    locations: list[str] | None,
    environment: dict | None,
    *,
    counterfactual: bool = False,
) -> list[float]:
    """Apply pymdp's binary cue and arm likelihoods to a flat prior."""
    env = _DETERMINISTIC_OUTCOMES if environment is None else environment
    v = _number(validity)
    reward = _number(env["reward_probability"])
    punishment = _number(env["punishment_probability"])
    dependent = env["dependent_outcomes"]
    if not isinstance(dependent, bool) or not all(0 <= p <= 1 for p in (v, reward, punishment)):
        raise ValueError("invalid TMaze probabilities or dependent_outcomes flag")
    if locations is None and (reward != 1 or punishment != 1):
        raise ValueError("noisy arm outcomes require locations")
    if locations is not None and len(locations) != len(cue_obs):
        raise ValueError("locations and observations must have the same length")
    # A[1] rows are no outcome, reward, punishment. Each pair gives the
    # likelihood when the visited arm is correct vs. incorrect.
    if dependent:
        arm_likelihoods = ((0.0, 0.0), (reward, 1 - reward), (1 - reward, reward))
    else:
        arm_likelihoods = ((1 - reward, 1 - punishment), (reward, 0.0), (0.0, punishment))
    post = np.array([0.5, 0.5], dtype=np.float64)
    traj: list[float] = []
    resolved = False
    for i, (cue, outcome) in enumerate(zip(cue_obs, outcome_obs, strict=True)):
        if type(cue) is not int or type(outcome) is not int or cue not in (0, 1, 2) or outcome not in (0, 1, 2):
            raise ValueError("unknown TMaze observation")
        if locations is None:
            if cue and outcome:
                raise ValueError("a TMaze cue and arm outcome cannot occur together")
            resolved = resolved or outcome != 0
            if resolved:
                traj.append(0.0)
                continue
        else:
            location = locations[i]
            if not isinstance(location, str) or location not in _LOCATIONS:
                raise ValueError("unknown TMaze location")
            if bool(cue) != (location == "cue_location"):
                raise ValueError("TMaze cue must occur exactly at cue_location")
            if location in _ARM_LOCATIONS:
                pair = arm_likelihoods[outcome]
                post *= pair if location == "left_arm" else pair[::-1]
            elif outcome:
                raise ValueError("arm outcome outside an arm")
        if cue:
            post *= (v, 1 - v) if cue == 1 else (1 - v, v)
        mass = float(post.sum())
        if mass == 0:
            # A perfect cue can contradict a later realized punishment. Only
            # the prefix before that impossible observation has a posterior.
            if counterfactual:
                break
            raise ValueError("TMaze observation has zero probability given the previous observations")
        post /= mass
        traj.append(float(shannon_entropy(post)))
    return traj


def _perfect_cue_error(
    cues: list[int], outcomes: list[int], locations: list[str], environment: dict, measured: list[float]
) -> float:
    """Maximum error on the defined prefix of the perfect-cue control."""
    control = _trajectory(cues, outcomes, 1.0, locations, environment, counterfactual=True)
    return max((abs(value - measured[i]) for i, value in enumerate(control)), default=0.0)


def _load(root: Path, parts: tuple[str, ...]) -> dict:
    return json.loads(root.joinpath(*parts).read_text(encoding="utf-8"))


def analytical_residual_at_validity(validity: float) -> float:
    """Closed-form residual E_o[H(r|o)] for a symmetric binary cue (reuses active_selection)."""
    return asel.score_policy(asel._symmetric_cue(validity)).residual_gap


def efe_menu_selects_cue(validity: float) -> bool:
    """Does the analytical EFE menu (cue at this validity) still pick the cue?"""
    menu = [asel._symmetric_cue(validity)] + [p for p in asel.canonical_policies() if p.name != "cue"]
    scores = [asel.score_policy(p) for p in menu]
    return asel.rank_by_efe(scores)[0].name.startswith("cue")


def build_payload(root: Path | None = None) -> dict[str, object]:
    """Certify the observable + quantitative bridge from the committed SI artifacts."""
    base = (root or Path(".")).resolve()
    trace = _load(base, _TRACE)
    summary = _load(base, _SUMMARY)
    steps = trace.get("steps") or []
    if not steps:
        raise ValueError("empty TMaze trace")

    environment = summary["config"]["environment"]
    cue_validity = _number(environment["cue_validity"])
    outcomes = {key: environment.get(key, default) for key, default in _DETERMINISTIC_OUTCOMES.items()}
    locations = [s["observation_names_by_modality"]["location"] for s in steps]
    belief_entropy = [_number(s["belief_entropy"]) for s in steps]

    cue_step = next((i for i, loc in enumerate(locations) if loc == "cue_location"), None)
    first_arm_step = next((i for i, loc in enumerate(locations) if loc in _ARM_LOCATIONS), None)
    cue_before_arm = cue_step is not None and first_arm_step is not None and cue_step < first_arm_step

    post_cue_entropy = belief_entropy[cue_step] if cue_step is not None else float("nan")
    entropy_drop_at_cue = (
        belief_entropy[cue_step - 1] - belief_entropy[cue_step] if cue_step is not None and cue_step > 0 else 0.0
    )
    entropy_collapses_at_cue = bool(entropy_drop_at_cue > 1e-3)

    analytical_residual = analytical_residual_at_validity(cue_validity)
    residual_match_abs = abs(analytical_residual - post_cue_entropy)
    quantitative_match = bool(residual_match_abs < _MATCH_TOL)

    efe_selects_cue_at_validity = efe_menu_selects_cue(cue_validity)

    # NC (a): blinded cue (validity 0.5) -> EFE no longer picks cue, residual re-opens.
    blinded_efe_picks_cue = efe_menu_selects_cue(0.5)
    blinded_residual = analytical_residual_at_validity(0.5)
    blinded_control_bites = bool(
        (not blinded_efe_picks_cue) and blinded_residual > analytical_residual + _MISMATCH_MARGIN
    )

    # NC (b): validity-specificity -- wrong validities must NOT match the SI entropy.
    mismatch_at_one = abs(analytical_residual_at_validity(1.0) - post_cue_entropy) > _MISMATCH_MARGIN
    mismatch_at_half = abs(analytical_residual_at_validity(0.5) - post_cue_entropy) > _MISMATCH_MARGIN
    match_is_validity_specific = bool(mismatch_at_one and mismatch_at_half)

    # Per-step trajectory bridge: the closed-form running-Bayesian belief entropy
    # predicts the pymdp SI agent's belief entropy at EVERY step, not just post-cue.
    cue_obs_by_step = [s["observations_by_modality"]["cue"] for s in steps]
    outcome_obs_by_step = [s["observations_by_modality"]["outcome"] for s in steps]
    analytical_traj = analytical_entropy_trajectory(
        cue_obs_by_step, outcome_obs_by_step, cue_validity, locations, environment=outcomes
    )
    per_step_abs_error = [abs(analytical_traj[i] - belief_entropy[i]) for i in range(len(steps))]
    max_trajectory_error_abs = max(per_step_abs_error) if per_step_abs_error else 0.0
    trajectory_match = bool(max_trajectory_error_abs < _MATCH_TOL)
    monotone_collapse_measured = bool(
        all(belief_entropy[i] >= belief_entropy[i + 1] - 1e-9 for i in range(len(belief_entropy) - 1))
    )
    monotone_collapse_predicted = bool(
        all(analytical_traj[i] >= analytical_traj[i + 1] - 1e-9 for i in range(len(analytical_traj) - 1))
    )
    # Controls along the WHOLE trajectory: wrong validity and shuffled observation
    # order must both break the match.
    wrong_validity_trajectory_max_error = _perfect_cue_error(
        cue_obs_by_step, outcome_obs_by_step, locations, outcomes, belief_entropy
    )
    wrong_validity_breaks_trajectory = bool(wrong_validity_trajectory_max_error > _MISMATCH_MARGIN)
    rev_traj = analytical_entropy_trajectory(
        cue_obs_by_step[::-1], outcome_obs_by_step[::-1], cue_validity, locations[::-1], environment=outcomes
    )
    shuffled_order_breaks_trajectory = bool(
        max(abs(rev_traj[i] - belief_entropy[i]) for i in range(len(steps))) > _MISMATCH_MARGIN
    )

    # A surprising noisy outcome can increase entropy on a realized path.
    monotone_required = _requires_monotone(cue_obs_by_step, outcome_obs_by_step, outcomes)
    ok = bool(
        cue_before_arm
        and entropy_collapses_at_cue
        and quantitative_match
        and efe_selects_cue_at_validity
        and blinded_control_bites
        and match_is_validity_specific
        and trajectory_match
        and (not monotone_required or (monotone_collapse_measured and monotone_collapse_predicted))
        and wrong_validity_breaks_trajectory
        and shuffled_order_breaks_trajectory
    )
    return {
        "schema": SCHEMA,
        "cue_validity": cue_validity,
        **({"outcome_model": outcomes} if outcomes != _DETERMINISTIC_OUTCOMES else {}),
        "realized_location_sequence": locations,
        "belief_entropy_by_step": belief_entropy,
        "cue_step": cue_step,
        "first_arm_step": first_arm_step,
        "cue_before_arm": cue_before_arm,
        "post_cue_belief_entropy": post_cue_entropy,
        "entropy_drop_at_cue": entropy_drop_at_cue,
        "entropy_collapses_at_cue": entropy_collapses_at_cue,
        "analytical_residual_at_env_validity": analytical_residual,
        "residual_entropy_match_abs": residual_match_abs,
        "quantitative_match": quantitative_match,
        "efe_selects_cue_at_validity": efe_selects_cue_at_validity,
        "blinded_control_bites": blinded_control_bites,
        "blinded_efe_residual_margin": float(blinded_residual - analytical_residual),
        "wrong_validity_trajectory_max_error": float(wrong_validity_trajectory_max_error),
        "match_is_validity_specific": match_is_validity_specific,
        "cue_obs_by_step": cue_obs_by_step,
        "outcome_obs_by_step": outcome_obs_by_step,
        "analytical_entropy_by_step": analytical_traj,
        "per_step_abs_error": per_step_abs_error,
        "max_trajectory_error_abs": max_trajectory_error_abs,
        "trajectory_match": trajectory_match,
        "monotone_collapse_measured": monotone_collapse_measured,
        "monotone_collapse_predicted": monotone_collapse_predicted,
        "wrong_validity_breaks_trajectory": wrong_validity_breaks_trajectory,
        "shuffled_order_breaks_trajectory": shuffled_order_breaks_trajectory,
        "ok": ok,
    }


def validate_payload(payload: dict[str, object]) -> list[str]:
    """Re-derive the bridge verdict from the stored trace-derived rows."""
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        return ["schema mismatch"]
    locations = payload.get("realized_location_sequence")
    measured = payload.get("belief_entropy_by_step")
    cues = payload.get("cue_obs_by_step")
    outcomes = payload.get("outcome_obs_by_step")
    model = payload.get("outcome_model", _DETERMINISTIC_OUTCOMES)
    if not isinstance(model, dict):
        return ["malformed outcome model"]
    if not all(isinstance(seq, list) and seq for seq in (locations, measured, cues, outcomes)):
        return ["missing bridge observation sequence"]
    if any(len(seq) != len(measured) for seq in (locations, cues, outcomes)):
        return ["bridge observation sequences disagree in length"]

    try:
        validity = _number(payload["cue_validity"])
        entropies = [_number(x) for x in measured]
        predicted = analytical_entropy_trajectory(cues, outcomes, validity, locations, environment=model)
        reverse = analytical_entropy_trajectory(
            cues[::-1], outcomes[::-1], validity, locations[::-1], environment=model
        )
        wrong_error = _perfect_cue_error(cues, outcomes, locations, model, entropies)
    except (KeyError, ValueError, TypeError, OverflowError) as exc:
        return [f"invalid bridge trajectory: {exc}"]

    cue = next((i for i, loc in enumerate(locations) if loc == "cue_location"), None)
    arm = next((i for i, loc in enumerate(locations) if loc in _ARM_LOCATIONS), None)
    if cue is None or arm is None:
        return ["the bridge requires both a cue and an arm visit"]
    issues: list[str] = []
    for name, index in (("cue_step", cue), ("first_arm_step", arm)):
        if type(payload.get(name)) is not int or payload[name] != index:
            issues.append(f"stored {name} disagrees with observed locations")

    # Recompute every control from the raw observations and measured entropies.
    # Check the stored predictions and errors against this independent reconstruction.
    post_cue = entropies[cue]
    drop = entropies[cue - 1] - post_cue if cue else 0.0
    residual = analytical_residual_at_validity(validity)
    blinded = analytical_residual_at_validity(0.5)
    residual_error = abs(residual - post_cue)
    errors = [abs(a - b) for a, b in zip(predicted, entropies, strict=True)]
    max_error = max(errors)
    for name, expected in (("analytical_entropy_by_step", predicted), ("per_step_abs_error", errors)):
        stored = payload.get(name)
        if not isinstance(stored, list) or len(stored) != len(expected):
            issues.append(f"stored {name} must have one value per observation")
            continue
        try:
            values = [_number(value) for value in stored]
        except (ValueError, OverflowError):
            issues.append(f"stored {name} must contain finite numbers")
            continue
        if any(value < 0 or abs(value - target) > 1e-12 for value, target in zip(values, expected, strict=True)):
            issues.append(f"stored {name} disagrees with observations")

    reverse_error = max(abs(a - b) for a, b in zip(reverse, entropies, strict=True))
    controls = {
        "cue_before_arm": cue < arm,
        "entropy_collapses_at_cue": drop > 1e-3,
        "quantitative_match": residual_error < _MATCH_TOL,
        "efe_selects_cue_at_validity": efe_menu_selects_cue(validity),
        "blinded_control_bites": not efe_menu_selects_cue(0.5) and blinded > residual + _MISMATCH_MARGIN,
        "match_is_validity_specific": all(
            abs(value - post_cue) > _MISMATCH_MARGIN for value in (blinded, analytical_residual_at_validity(1.0))
        ),
        "trajectory_match": max_error < _MATCH_TOL,
        "wrong_validity_breaks_trajectory": wrong_error > _MISMATCH_MARGIN,
        "shuffled_order_breaks_trajectory": reverse_error > _MISMATCH_MARGIN,
    }
    monotonicity = {
        "monotone_collapse_measured": all(a >= b - 1e-9 for a, b in zip(entropies, entropies[1:])),
        "monotone_collapse_predicted": all(a >= b - 1e-9 for a, b in zip(predicted, predicted[1:])),
    }
    for name, expected in {**controls, **monotonicity}.items():
        if payload.get(name) is not expected:
            issues.append(f"stored {name} disagrees with observations")
    if _requires_monotone(cues, outcomes, model):
        controls.update(monotonicity)
    issues.extend(f"failed bridge control: {name}" for name, passed in controls.items() if not passed)
    if payload.get("ok") is not all(controls.values()):
        issues.append("stored ok disagrees with re-derived verdict")

    for name, expected in {
        "post_cue_belief_entropy": post_cue,
        "entropy_drop_at_cue": drop,
        "analytical_residual_at_env_validity": residual,
        "residual_entropy_match_abs": residual_error,
        "blinded_efe_residual_margin": blinded - residual,
        "wrong_validity_trajectory_max_error": wrong_error,
        "max_trajectory_error_abs": max_error,
    }.items():
        try:
            matches = math.isclose(_number(payload.get(name)), expected, rel_tol=0.0, abs_tol=1e-12)
        except (ValueError, OverflowError):
            matches = False
        if not matches:
            issues.append(f"stored {name} disagrees with observations")
    return issues


if __name__ == "__main__":  # pragma: no cover - runnable self-check
    p = build_payload(Path("."))
    print(json.dumps(p, indent=2, sort_keys=True))
    assert p["ok"] and validate_payload(p) == [], "si_bridge certificate failed"
    print("\nsi_bridge self-check OK")
