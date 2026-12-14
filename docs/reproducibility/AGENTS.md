# reproducibility/ — Agent Notes

## Purpose

Quickstart guidance for regenerating outputs and rendering the PDF. Documentation
only — the authoritative contract is
[`../reference/rendering-reproducibility.md`](../reference/rendering-reproducibility.md).

## Local Rules

- Keep this directory documentation-only. Producers live in
  [`../../scripts/`](../../scripts/), logic in [`../../src/`](../../src/),
  outputs in `output/`.
- Never instruct anyone to hand-edit a generated artifact to pass a claim.
  Regenerate the producer that owns the artifact; that is the whole contract.
- Do not hard-code volatile counts or numbers. Hydrated values come from
  `output/data/manuscript_variables.json` via the single hydration boundary
  (`scripts/z_generate_manuscript_variables.py`).
- The [standalone renderer](../../scripts/render_pdf.py) delegates to
  [the project PDF implementation](../../src/manuscript/pdf_render.py).
  Check its receipt and PDF together.
- For [optional Template instructions](../../README.md#optional-template-pipeline),
  record the Template commit with `git rev-parse HEAD` in that checkout.
  Verify `./run.sh --pipeline --help` and the qualified project location before use.
  On the [documented revision](https://github.com/docxology/template/blob/5935c953aecae1ed489418e2c70fce7c4894eb9c/docs/RUN_GUIDE.md),
  inspect `scripts/pipeline/stage_01_test.py --help` and
  `scripts/pipeline/stage_03_render.py --help` with the prepared Template
  Python interpreter. A stage’s help confirms its options only. Check the
  [outputs on both sides](README.md#check-an-optional-template-build) for a pipeline run.
- When the producer order, hydration, figure rendering, copied-output parity, or
  sheaf reproducibility contracts change, update
  [`../reference/rendering-reproducibility.md`](../reference/rendering-reproducibility.md)
  first, then reconcile these quickstart pages.

## Verification

Run the documentation gate from the project root. For analysis or PDF
changes, follow the [standalone sequence](../../README.md#quick-start) after
the gate. It records negative controls before generating the artifacts.

```bash
uv sync --locked --extra dev
uv run --locked --extra dev python scripts/gate.py docs
```
