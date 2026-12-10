from pathlib import Path

import pytest

from on_policy_distillation_gnn.parser import GNNParseError, parse_gnn_file
from on_policy_distillation_gnn.concordance import concordance_holds, parity_gaps

ROOT = Path(__file__).resolve().parents[1]
TOY = ROOT / "gnn" / "bernoulli_toy.gnn.md"
GRAPH_WORLD = ROOT / "gnn" / "graph_world.gnn.md"


def test_parse_bernoulli_toy() -> None:
    model = parse_gnn_file(TOY)
    assert model.has("J")
    assert model.ontology["J"] == "CrossStreamCouplingPotential"


def test_parse_graph_world_gnn() -> None:
    model = parse_gnn_file(GRAPH_WORLD)
    assert model.has("node")
    assert model.ontology["goal_reached"] == "GraphWorldReachability"
    assert any(edge.label == "reachability_witness" for edge in model.connections)
    assert model.variable("goal").value.ravel().tolist() == [0.0]
    assert model.variable("goal_reached").value is None


def test_spec_initial_parameterization_matches_model_builders() -> None:
    """Declared values are the ones the builders set, not fitted or invented numbers."""
    import numpy as np

    from analytical.bernoulli_toy import ising_coupling, symmetric_mean_field_prior
    from simulation.tmaze_model import build_initial_state_priors, build_tmaze_environment

    toy = parse_gnn_file(TOY)
    prior_e1, _ = symmetric_mean_field_prior()
    assert np.array_equal(toy.variable("J").value, ising_coupling())
    assert np.array_equal(np.ravel(toy.variable("E1").value), prior_e1)

    tmaze = parse_gnn_file(TOY.parent / "si_tmaze.gnn.md")
    d_loc, d_reward = build_initial_state_priors(build_tmaze_environment())
    assert np.array_equal(np.ravel(tmaze.variable("loc").value), np.ravel(np.asarray(d_loc)))
    assert np.array_equal(np.ravel(tmaze.variable("reward_loc").value), np.ravel(np.asarray(d_reward)))


def test_concordance_holds_for_toy() -> None:
    model = parse_gnn_file(TOY)
    assert concordance_holds(model)


def test_missing_section_raises() -> None:
    from on_policy_distillation_gnn.parser import parse_gnn

    with pytest.raises(GNNParseError):
        parse_gnn("## GNNSection\nonly\n")


def test_parity_gaps_when_ontology_incomplete() -> None:
    from dataclasses import replace

    model = parse_gnn_file(TOY)
    broken = replace(model, ontology={k: v for k, v in model.ontology.items() if k != "J"})
    gaps = parity_gaps(broken)
    assert any("J" in g for g in gaps)


def test_gnn_roundtrip_detects_lossy_payload(project_root: Path) -> None:
    """The GNN round-trip must FAIL on an unrepresentable field (not be a dict==itself tautology)."""
    from roadmap_tracks.formal_interop import _gnn_paths, _model_payload, roundtrip_payload_lossless

    paths = _gnn_paths(project_root)
    assert paths, "expected at least one .gnn.md file"
    payload = _model_payload(paths[0])
    # Clean real payload round-trips losslessly through GNN text.
    assert roundtrip_payload_lossless(payload) is True
    # A connection label with whitespace cannot survive the `\\w+` edge grammar:
    # serializing and re-parsing must report a loss, proving the gate is not vacuous.
    assert payload["connections"], "expected connections in the toy model"
    corrupted = {**payload, "connections": [dict(payload["connections"][0]), *payload["connections"][1:]]}
    corrupted["connections"][0]["label"] = "bad label"
    assert roundtrip_payload_lossless(corrupted) is False


def test_initial_parameterization_follows_v6_single_group_rule() -> None:
    """One brace group is 1-D unless the declaration names the leading axis."""
    from on_policy_distillation_gnn.parser import parse_gnn

    def parsed(state_block: str, values: str):
        text = f"""## GNNSection

S

## GNNVersionAndFlags

GNN v1.1

## ModelName

M

## StateSpaceBlock

{state_block}

## Connections

v>v

## InitialParameterization

{values}
"""
        return parse_gnn(text)

    vector = parsed("v[2,1,type=float]", "v={(0.25, 0.75)}").variable("v")
    assert vector.value.tolist() == [0.25, 0.75]
    matrix = parsed("v[1,2,type=float]", "v={(0.25, 0.75)}").variable("v")
    assert matrix.value.tolist() == [[0.25, 0.75]]


# --- _parse_param_blocks unit coverage (Run-6, AI-HYGIENE-1) -----------------


def test_parse_param_blocks_happy_path() -> None:
    from on_policy_distillation_gnn.parser import _parse_param_blocks

    body = """
A = {(0.9, 0.1), (0.1, 0.9)}
b = {0.5, 0.5}
"""
    params = _parse_param_blocks(body)
    assert set(params) == {"A", "b"}
    assert params["A"].shape == (2, 2)
    assert abs(float(params["A"][0, 0]) - 0.9) < 1e-12
    assert params["b"].shape == (2,)


def test_parse_param_blocks_unbalanced_braces_raise() -> None:
    import pytest as _pytest

    from on_policy_distillation_gnn.parser import GNNParseError, _parse_param_blocks

    with _pytest.raises(GNNParseError, match="unbalanced braces"):
        _parse_param_blocks("A = {(0.9, 0.1), (0.1, 0.9)")


def test_parse_param_blocks_empty_and_comment_only_bodies() -> None:
    from on_policy_distillation_gnn.parser import _parse_param_blocks

    assert _parse_param_blocks("") == {}
    assert _parse_param_blocks("# only a comment line\n# another\n") == {}


def test_parse_param_blocks_skips_comment_lines_between_blocks() -> None:
    from on_policy_distillation_gnn.parser import _parse_param_blocks

    body = """
# C = {9.0, 9.0}  (commented out -- must NOT be parsed)
D = {0.25, 0.75}
"""
    params = _parse_param_blocks(body)
    assert set(params) == {"D"}
    assert abs(float(params["D"][1]) - 0.75) < 1e-12
