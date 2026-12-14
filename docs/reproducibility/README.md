# Reproducibility docs

Everything a reader needs to regenerate this project's outputs and the PDF, and
to understand why the result is deterministic and auditable. These pages are the
quickstart layer over the authoritative contract in
[`../reference/rendering-reproducibility.md`](../reference/rendering-reproducibility.md).

| Page | Read it when you need to |
| --- | --- |
| [`artifacts.md`](artifacts.md) | Understand the `output/` layout, what is regeneratable, deterministic seeds, and the validation pass. |
| [`rendering.md`](rendering.md) | Check the standalone PDF prerequisites, receipt and common failure modes. |
| [`standalone-vs-template.md`](standalone-vs-template.md) | Compare standalone and Template responsibilities. Use the current commands below. |
| [`test-isolation-soak-2026-06-13.md`](test-isolation-soak-2026-06-13.md) | Inspect the latest `AI-TEST-ISOLATION-1` diagnostic soak, failing seeds, and same-seed rerun evidence. |
| [`AGENTS.md`](AGENTS.md) | Get the short agent rules for this directory. |

## Reproduce from a fresh checkout

Follow the [standalone quick start](../../README.md#quick-start), including
the negative controls. If the chain fails, inspect its last reported
producer and the validation report before retrying. A successful run
without `--render` establishes analysis and validation only. For a PDF,
check the [render receipt](render-receipt.json) against the local file.
The recorded SHA-256 belongs to the build identified in that receipt.

## Check an optional Template build

The [Template run guide](https://github.com/docxology/template/blob/5935c953aecae1ed489418e2c70fce7c4894eb9c/docs/RUN_GUIDE.md)
describes project discovery and stage order. Older examples in the
rendering guides use historical script names. The following flags apply
to Template's pipeline, independently of this project's simulation settings.

From a prepared Template root, run `./run.sh --pipeline --help` and verify
that the core mode is available. Confirm that the linked project points to
the intended checkout before launching the pipeline.

```bash
project=working/active_inference_on_policy_distillation
test -f "projects/$project/docs/manuscript/config.yaml" &&
  ./run.sh --pipeline --project "$project" --mode core
```

After the pipeline succeeds, inspect the project's `projects/$project/output/`
and the Template copy at `output/$project/`. Compare the expected PDF and
web artifacts on both sides. A render stage alone cannot confirm that the
copy step ran.

## Core principle

Authored fragments and configuration produce deterministic data, figures,
composed Markdown, hydrated Markdown, PDF, web, and copied root outputs.
**Do not hand-edit generated artifacts to make a claim pass; regenerate the
producer that owns the artifact.** Everything under
`output/` is regeneratable.
