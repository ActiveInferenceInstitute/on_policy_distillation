# GitHub automation agent guide

See the [automation guide](AUTOMATION.md) for the release gate and dependency updates.

- Check steps in `workflows/ci.yml` and `workflows/pr-advisory.yml` invoke arms
  of `scripts/gate.py`. Never restate an arm's argv in a workflow — add or
  change the arm, then point the step at it.
- Keep the `ci.yml` job key (`release-gate`) and its display name
  (`gnn conformance (pinned)`) stable; `GNN.md` quotes them. The advisory job
  keeps its own distinct name (`PR advisory (lint, docs)`).
- Pin third-party actions by commit SHA with a `# vX.Y.Z` comment; do not use
  floating major tags.
- The suite is not self-contained: it reads the generated artifact tree, so
  `ci.yml` must run the `chain` arm before `full`.
- Set `ON_POLICY_DISTILLATION_GNN_ROOT` at job level in `ci.yml` so `gnn` and
  `full` use the same provisioned checkout.
- Do not add a separate `scripts/validate_outputs.py` step; the chain already
  runs it and a workflow cannot validate a tree it never built.
- `pandoc` is required by the typography contract test, so `ci.yml` installs it
  before the arms that run tests. The advisory lane runs only `lint` and `docs`,
  which do not run that test, so it does not install pandoc.
- Validate workflow edits in a pull request; the release gate is what proves the
  change.
