# Changelog

## Pending — local GNN package renamed (2026-12-09)

- **`src/gnn/` is now `src/on_policy_distillation_gnn/`**: the project-owned
  parser, model, concordance and upstream-conformance modules no longer install
  under the top-level import name `gnn`, which belongs to the
  Generalized_Notation_Notation distribution, so both packages can share one
  environment. Imports, scripts, tests and docs follow; `from gnn.parser import
  ...` becomes `from on_policy_distillation_gnn.parser import ...`. The `gnn/`
  model directory and the `gnn/upstream.json` pin stay where they are, and
  references to upstream GNN modules (`gnn.importers`, `gnn.parsers`) are
  unchanged.
