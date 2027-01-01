# Workflows

`ci.yml` is the heavy release gate (`on-policy-distillation-ci`, job key
`release-gate`, display name `gnn conformance (pinned)`). It runs on a weekly
schedule (Mondays 05:23 UTC) and `workflow_dispatch`, so its long arms never
gate ordinary pull requests.

`pr-advisory.yml` is the bounded advisory pull-request lane
(`on-policy-distillation-pr-advisory`, job `pr-advisory`, display name
`PR advisory (lint, docs)`). It runs on `pull_request` and pushes to `main` with
a 15-minute timeout, one locked environment, uv caching, and only the `lint` and
`docs` arms; it is not required and does not replace the release gate.

Each gate job is deliberately one job; its check steps invoke
[`../../scripts/gate.py`](../../scripts/gate.py): one locked environment, then
the configured arms. The full gate runs `lint`, `docs`, `gnn`,
`negative-controls`, `chain`, and `full`. The suite reads generated artifacts,
so the `chain` arm is required on a clean checkout. `pandoc` is installed in
`ci.yml` because the typography contract test renders the combined `.tex`; the
advisory lane does not run that test.

Local equivalent — the same arms, in the same order, in the same interpreter
environment (`python scripts/gate.py --list` prints each arm's argv):

```bash
uv sync --locked --extra dev
uv run --extra dev python scripts/gate.py all
```

`all` is `lint, docs, gnn, negative-controls, chain, full`. The `render` arm is not part of CI.
