# GNN conformance

`gnn conformance (pinned)` is the display name of the `release-gate` job in
[`workflows/ci.yml`](workflows/ci.yml). The job key is `release-gate`; the
workflow name is `on-policy-distillation-ci`. That heavy release gate runs on a
weekly schedule and `workflow_dispatch`; the advisory PR lane in
[`workflows/pr-advisory.yml`](workflows/pr-advisory.yml) runs only the `lint`
and `docs` arms and never runs the `gnn` or `full` arms.

## The pin

The canonical pin file is [`../gnn/upstream.json`](../gnn/upstream.json), schema
`gnn-importer-pin/v1` (there is no `.github/gnn-pin.json`). It records:

| Field | Value |
| --- | --- |
| `repository` | `https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation` |
| `commit` | `fe5f9cc0d717e71e3855e0029843da4cc98ef3d4` |
| `tag` / `version` | `v6.0.0` / `6.0.0` |
| `parser_module` / `parser_class` | `gnn.parsers.markdown_parser` / `MarkdownGNNParser` |

`tests/test_gnn_upstream_conformance.py` pins the pin itself (`CANONICAL_TAG` /
`CANONICAL_COMMIT`), so a silent re-pin fails instead of passing unnoticed.

## What the job validates

The pin's shape, schema, repository identity, this pointer and the shipped
specifications are validated by the estate's shared reader,
`src/gnn/importers.py` in the pinned upstream release (the
[GNN-FEP contract](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/main/docs/workflows/gnn-fep.md)).
The arm runs it from the pinned revision:

```
python -m gnn.importers check --repo . --require-pointer \
    --workflow .github/workflows/ci.yml --job release-gate
```

The `src/gnn` tree is extracted from the pinned commit with `git archive` onto
`PYTHONPATH` and executed by the pinned checkout's own interpreter, so the reader
and the parser it validates are the pinned release's bytes rather than a live
working tree's. `--require-pointer` makes this file checkable: it must name the
pin file, the pinned revision, `ci.yml` and the `release-gate` job key.

The arm then runs `tests/test_gnn_upstream_conformance.py` and
`tests/test_gnn.py`. The first extracts `src/gnn` from the pinned commit with
`git archive`, runs the pinned `gnn.parsers.markdown_parser.MarkdownGNNParser`
under the pinned checkout's own interpreter, and compares normalized digests
against the project-owned parser in [`../src/on_policy_distillation_gnn/parser.py`](../src/on_policy_distillation_gnn/parser.py)
for every shipped `gnn/*.gnn.md` spec — `bernoulli_toy`, `graph_world`,
`si_tmaze` — plus a leniency mutant (the doubled-space
`## ActInf  Ontology  Annotation` heading) as the non-vacuity control. The digest
comparison is the member's own evidence: the shared reader validates the pin and
the specification syntax, not digest equality with the project parser.

## How the job provisions it

Check steps invoke arms of [`../scripts/gate.py`](../scripts/gate.py);
setup remains in the workflow, and check argv is owned by the entry point.

For local conformance, first save the independently frozen [bootstrap](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/e9fc507386259a6d04f45ae0e1e5991d0b0cec28/gnn_bootstrap.py) and [source manifest](https://github.com/ActiveInferenceInstitute/Generalized_Notation_Notation/blob/56024aa2ba7a07864eb9c985df2d23dc1914392d/interop/v6.0.0-fe5f9cc0-source-manifest.json). Use the raw file bytes. The gate requires both selectors and verifies both SHA-256 digests before importing the parser. Keep them set for the coverage arm when running the [full gate sequence](../docs/development/gate.md#arms).

```bash
export GNN_BOOTSTRAP=/absolute/path/to/gnn_bootstrap.py
export GNN_SOURCE_MANIFEST=/absolute/path/to/v6.0.0-source-manifest.json
uv run --locked --extra dev python scripts/gate.py gnn
```

The `gnn` and `full` arms honor an explicit `ON_POLICY_DISTILLATION_GNN_ROOT`
selection (empty values fail). Without it, a usable sibling
`Generalized_Notation_Notation` checkout is read-only input, otherwise
`output/gnn-pin/` is provisioned. The sibling slot is never a provisioning
destination. Occupied unusable destinations are refused, not repaired.
Provisioning fetches the pin and its tag, creates a Python 3.12 environment,
and installs `numpy`, `defusedxml`, and `psutil` there.

The workflow sets `ON_POLICY_DISTILLATION_GNN_ROOT` at job level, so the `full`
arm runs the conformance tests against the same checkout: an explicit selection
makes an unavailable or divergent checkout a failure rather than a skip, and the
90% coverage gate never silently loses the pinned-parser half. The arm also
appends `gnn-version=6.0.0` to `$GITHUB_STEP_SUMMARY`, and prints the tag,
version, commit, and checkout path.

## Action pins

The [release workflow](workflows/ci.yml) pins `actions/checkout` and
`astral-sh/setup-uv` directly. For [hosted cache evidence](../docs/development/hosted-window.md),
match the setup step to the action commit in the workflow at the tested
checkout. The unused estate composite action pin is
`ActiveInferenceInstitute/.github/.github/actions/setup-python-uv@7159e67315330aac8e414aebae0ad1e999a41448`.
