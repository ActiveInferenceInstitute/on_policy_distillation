# GNN model specifications

Generalized Notation Notation (GNN) source specifications — the canonical,
human- and machine-readable description of each Active Inference model.

- `bernoulli_toy.gnn.md` — the Bernoulli coupling toy model.
- `si_tmaze.gnn.md` — the sophisticated-inference T-maze model.
- `graph_world.gnn.md` — the deterministic four-node graph-world model
  (start → cue → choice → goal; see `../docs/models/graph-world.md`).
- `upstream.json` — custody pin: the upstream repository, the exact commit, the
  upstream `version` string from that revision's `pyproject.toml`, and the date
  it was recorded, plus `tag` and the parser module/class the conformance check
  exercises as convenience fields.

The pin is read and validated by the estate's shared reader,
`gnn.importers` (GNN `src/gnn/importers.py`), which requires
`schema: gnn-importer-pin/v1` and reports missing, non-string, or unsupported
schema identifiers. The `gnn` gate arm runs that reader from the pinned
revision — extracting `src/gnn` at the pinned commit and using the checkout's
own interpreter — with `--require-pointer --workflow .github/workflows/ci.yml
--job release-gate`. The repository keeps no second pin reader.

Parsed by `../src/on_policy_distillation_gnn/parser.py`; concordance with the other tracks is checked by
`../src/on_policy_distillation_gnn/concordance.py`. Use the canonical `## ActInfOntologyAnnotation`
section heading (the spaced variant is accepted only as a historical alias).

Conformance: `tests/test_gnn_upstream_conformance.py` runs the pinned upstream
parser against every shipped specification and requires digest equality. The
upstream parser is executed with the GNN checkout's own interpreter, with the
pinned commit's `src/gnn` extracted from Git onto `PYTHONPATH`, so the bytes
under test are the pinned release's bytes rather than the live working tree's.
When the sibling checkout is unavailable the test skips with an explicit
reason; set `ON_POLICY_DISTILLATION_GNN_ROOT` to select a checkout explicitly.
CI provisions the pinned revision into `$RUNNER_TEMP/gnn` and sets that
variable, so an unavailable or divergent checkout fails the release gate
instead of skipping the pinned-parser half.

Model authoring starts from the GNN
[template library](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/main/docs/templates/README.md)
and the
[syntax reference](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/main/docs/gnn/reference/gnn_syntax.md);
the
[framework integration guide](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/main/docs/gnn/integration/framework_integration_guide.md)
covers running a specification through the upstream render/execute pipeline
instead of this project's reader.
