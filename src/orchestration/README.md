# Orchestration

- `pipeline_manifest.py` — declares the analysis stages (sweep, simulation,
  figures, variable injection, validation, composition) and their expected
  inputs/outputs, used to drive and verify the run.
- [`release_window.py`](release_window.py) checks workflow, job and cache evidence
  before summarizing [hosted release timings](../../docs/development/hosted-window.md).
