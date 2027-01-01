# Workflow agent guide

- Keep the heavy release gate in `ci.yml` as one job (`release-gate`) on a weekly
  schedule and `workflow_dispatch`. The bounded advisory PR lane is the separate
  single-job `pr-advisory.yml` (`pr-advisory`, display name
  `PR advisory (lint, docs)`) on pull requests and pushes to `main`.
- Every Python step is an arm of `scripts/gate.py`; neither workflow restates
  an argv. Change the arm, not the step.
- Pin actions by commit SHA (`actions/checkout`, `astral-sh/setup-uv`) and keep
  the `# vX.Y.Z` comment accurate. The jobs use `astral-sh/setup-uv` directly;
  they do not use the estate `setup-python-uv` composite action.
- Run every Python step through `uv run --extra dev`; a bare `uv run` syncs
  without the `dev` extra and drops pytest.
- Sync once (`uv sync --locked --extra dev`) and let the arms share that
  environment; `--locked` already refuses an out-of-date `uv.lock`.
- Install `pandoc` in `ci.yml` before the arms that run tests;
  `tests/test_typography_contract.py` fails with
  `RuntimeError: pandoc not found on PATH` without it. The advisory lane runs
  only `lint` and `docs`, which do not run that contract, so it omits the apt
  install.
- Keep `enable-cache: true` with `cache-dependency-glob: uv.lock` on the advisory
  lane's `setup-uv` step.
- Set `ON_POLICY_DISTILLATION_GNN_ROOT` at job level in `ci.yml` so the `full`
  arm reuses the checkout the `gnn` arm provisioned instead of skipping the
  conformance half.
- Do not run `scripts/validate_outputs.py` as its own step; the chain builds and
  validates the artifact tree.
- Keep the advisory lane non-required; it does not replace the full release gate.
- A workflow edit is a release-gate edit: prove it in a pull request.
