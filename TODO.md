# active_inference_on_policy_distillation TODO

This roadmap tracks remaining or externally-gated work only. It is not the
current artifact contract and it does not create publication claims. Current
publication claims remain deterministic, public, locally reproducible, and
toy-only. The live system uses stable canonical track IDs; future work should
deepen canonical tracks such as `provenance`, `replay_matrix`, `sensitivity`,
`uncertainty`, `model_checking`, `interop`, `adversarial_audit`,
`evidence_fields`, `release_bundle`, `theorem_traceability`, `gate_ergonomics`,
`artifact_diffoscope`, `proof_extraction`, `state_space_catalog`,
`causal_ablation`, `artifact_license`, and `release_notes` rather than adding
`_vN` siblings.

Status: ACTIVE — sustainable maintenance model | Owner: DAF | Last reviewed: 2026-11-12

### 2026-11-13 source-only qualification

Preserved correctness repairs are being qualified through parent-admitted
local test executions, not by treating authored regressions as executed proof.
The complete source/receipt/failure inventory is returned in
`resume-qualification-rl-result.json`. Initial execution exposed validator
facade forwarding, manuscript-config receipt binding, and cold hydration/release
ordering defects; their corrections retain strict default release acceptance.
Ordinary artifact production does not manufacture observations.

The four active roadmap rows below remain open for their actual evidence or
owner decisions. Original qualification used released pymdp 1.0.4 and retains
its categorical-SI producer failure. Main subsequently adopted 1.0.5 in #25;
that dependency change alone is not acceptance of the categorical-SI repair.
Lean/Mathlib research, the five-run idle-host soak, venue decisions, and future
empirical scope are not closed by focused source qualification. Historical
closures remain dated records rather than fresh publication approval.

## Historical baseline (2026-08-02)

The project is a mature, validated multi-track toy Active Inference exemplar. Its
science is publication-grade and its committed source, tests, and metadata are
coherent: `ruff check` clean, the analytical/first-principles/simulation cores
red-team clean with non-vacuous negative controls, and the metadata surfaces are
version-/DOI-consistent (v1.0.2).

> **Honest measured caveat (2026-08-01 red-team pass):** the gitignored
> `output/` tree must be regenerated before the pipeline is green, and a fully
> fresh `output/` exposes **two genuine reproducibility gaps that the committed
> source alone cannot currently bridge**: (1) `generate_firstprinciples.py` ran
> before `generate_toy_sweep_tracks.py` in the declared analysis order even
> though its `precision_ledger` reads that producer's
> `analytical_observable_sweep.json` — a clean-checkout ordering failure (now
> **FIXED** by reordering the manifest + config); and (2) the `figure_hash_manifest`
> integration-audit gate hard-requires publish-time `transmission_*.png` bookend
> images that no script in this standalone repo produces, so a totally fresh
> `output/` cannot converge `validate_outputs`/`z_generate_manuscript_variables`.
> This second gap was **MAJOR `OPD-CLEAN-CHECKOUT-1`** and is closed (see
> "Previously-scoped Majors" below). A stale red `validation_report.json` can
> still mask the fixed point: run the `chain` arm rather than reading one.

## Completed / Closed (this pass)

The following were genuinely fixed in source/tests/metadata across the 2026-08-01
red-team pass and the later estate and dependency passes. They no longer need
open roadmap rows.

- **GNN upstream custody and conformance (2026-11-12)** — `gnn/upstream.json`
  pins the canonical Generalized_Notation_Notation release (v5.1.0, commit
  `75c834bd8519dc7b5adc4d24f16bf393cfd1ecdf`; previously v5.0.3 at
  `8f293d9ba810e6eda5c09842d9c7ed9ffa5f92c1`), the `gnn` arm validates it with
  the estate's shared reader `gnn.importers` (GNN-FEP cutover), and
  `tests/test_gnn_upstream_conformance.py` requires digest equality between the
  project-owned parser and the pinned upstream parser (run out-of-process with
  the pinned commit's `src/gnn` extracted onto `PYTHONPATH`, with a
  doubled-space-heading mutant as the non-vacuity control). The shipped specs now use
  the canonical `## ActInfOntologyAnnotation` heading and carry
  `ModelAnnotation` / `Time` / `Footer` sections; the round-trip writer emits
  the canonical heading too. Evidence: `uv run --extra dev python scripts/gate.py gnn`
  (`0745938`, #21; the pin pointer is recorded in `.github/GNN.md`). MINOR.

- **`inferactively-pymdp` pin (2026-11-12)** — `pyproject.toml` pins
  `inferactively-pymdp==1.0.5` (from 1.0.4) and `uv.lock` records the 1.0.5
  sdist/wheel hashes; `pymdp.yaml` carries runtime planner settings only, so
  this is the single live version literal, and `src/simulation/pymdp_runtime.py`
  reads the installed version from package metadata at run time. #25 records
  byte-identical pymdp-derived artifacts and a warning-free
  `pymdp_runtime_diagnostics.json` under the new pin. Evidence:
  `pyproject.toml`, `uv.lock` (`4e1195d`, #25). MINOR.

- **Single gate entry point (2026-11-12)** — `scripts/gate.py` owns every
  check's argv (`lint`, `fast`, `full`, `docs`, `gnn`, `chain`, `render`, `all`)
  and CI calls those arms instead of restating commands, so the command this
  file quotes and the command CI runs cannot drift; `--list` prints each arm's
  argv. Evidence: `uv run --extra dev python scripts/gate.py --list`
  (`258e86a`, #20). MINOR.

- **Pipeline ordering** — `generate_firstprinciples.py` now runs after
  `generate_toy_sweep_tracks.py` in both `src/artifact_contracts.py`
  `DEFAULT_ANALYSIS_SCRIPTS` and `docs/manuscript/config.yaml` (kept in sync; the
  `test_pipeline_manifest` order-contract test still passes). This was a genuine
  clean-checkout ordering failure: `precision_ledger.build_payload` reads
  `output/data/analytical_observable_sweep.json` (producer
  `generate_toy_sweep_tracks`). MEDIUM.
- **Committed-doc staleness** — `docs/reference/method-inventory.md` was stale
  vs source, reddening `test_method_inventory_checked_in_doc_is_current`.
  Regenerated via `scripts/generate_method_inventory.py`. MEDIUM.
- **Metadata DOI parity** — `codemeta.json` `identifier` carried only the
  concept DOI while `CITATION.cff`/`.zenodo.json`/README advertise the v1.0.2
  version record `10.5281/zenodo.20749817`; aligned `identifier` to that version
  DOI. MEDIUM.
- **Metadata keyword typo/parity** — removed the duplicated/errant
  `"generalized notation notation"` token from `codemeta.json` keyword list and
  aligned the keyword set with `CITATION.cff`/`.zenodo.json`. MINOR.
- **Fresh-checkout test fragility** — `test_lean_boundary.py::*`
  (`proof_extraction_index.json`) and `test_layers_report.py::`
  `test_track_improvement_scope_table_renders_all_live_rows`
  (`track_improvement_scope.json`) read gitignored `output/` artifacts with no
  guard, so the fast lane failed on a fresh checkout; added `pytest.skip`
  guards consistent with the repo's existing convention. MEDIUM.
- **`.aii/` sidecar doc contract** — the recent InstituteOS sidecar (`.aii/`,
  `config.yaml` only) lacked the `AGENTS.md`/`README.md` required by
  `test_documentation_contracts` for every meaningful directory, reddening
  `test_meaningful_project_dirs_have_agents_and_readme`; added concise
  metadata-only sidecar docs. MEDIUM.
- **Free-energy zero-support flooring inconsistency** — in
  `src/analytical/free_energy.py`, `free_energy` and `marginal_free_energy`
  silently floored `ln(0)` to a large finite value (`_LOG_FLOOR`), returning
  finite (≈344 / ≈690) exactly where a prior-without-support makes the free
  energy infinite; `kl_divergence` and the newer
  `firstprinciples/energy._expected_log` already returned `inf`. Replaced the
  floor with `_expected_log` (mirrors the first-principles module) so both
  functions now return `+inf`, consistent with `kl_divergence`. Added three
  regression tests covering the zero-support `inf` and the full-support finite
  case. Live toy priors are full-support, so no manuscript numbers change.
  MEDIUM.

## Historical release status (v1.0.2)

**Resolved for this release (v1.0.2):**
- Title aligned to the full paper title across `config.yaml`, `CITATION.cff`,
  `.zenodo.json`, `codemeta.json`. Version `1.0.2` unified across all surfaces.
- License **MIT** confirmed for the standalone release (the umbrella template is
  Apache-2.0; this project ships its own MIT `LICENSE`).
- Target repo **`ActiveInferenceInstitute/on_policy_distillation`** (public) set
  across all metadata surfaces.
- `OPD-ACTIVE-XVENDOR-1` cross-vendor audit (GPT-5.4/codex) **complete — READY,
  no blocking issues**: the active-selection identities are independently
  re-derived correct, the negative controls are non-vacuous, and no manuscript
  claim overstates the finite toy.

> Note: a red-team pass in 2026-08 confirmed this file's earlier prose had
> drifted back toward "v1.0.0" in the release-mechanics block while all metadata
> surfaces were v1.0.2; that drift was corrected here so the release instructions
> cannot re-mint the wrong version DOI.

**Release mechanics (at next publish time):**
- `scripts/publish_project_release.py --project working/active_inference_on_policy_distillation
  --tag v1.0.2 --repo ActiveInferenceInstitute/on_policy_distillation --production
  --reserve-doi-first` reserves the Zenodo DOI, bakes `publication.doi` / `version_doi`
  + the release date into `config.yaml`, deterministically re-renders the DOI-stamped
  PDF, pushes/releases on GitHub, and deposits to Zenodo. `CITATION.cff` `date-released`,
  `config.yaml` `paper.date`, and `codemeta.json` `dateModified` are set to the real
  release date at tag time.
- **Confidentiality:** the published public repo is the source of truth; never
  commit `output/` (gitignored) or the local `_vN` track surface into the template.

**Deferred to post-publication / venue time (not blockers):**
`OPD-LEAN-REAL-IDENTITY-1` (real-valued Lean identity, needs Mathlib),
`REVIEW-FIGURE-RELOCATION-1`, `TMAZE-MATRIX-TABLE-1` (venue-dependent figure
choices), `AI-TEST-ISOLATION-1` (idle-host soak). Detail in the Active roadmap
below. Everything under "Blocked scope" stays out of scope until its unblock
gates exist.

## Promotion rule

A future capability becomes live only after every row below is satisfied in the
repository and passes under the core pipeline. Each roadmap row must identify a
proving artifact, a gate or typed predicate, and a negative control before
implementation begins.

| Requirement | Minimum proof before promotion |
| --- | --- |
| Producer | Configured script or renderer in the analysis DAG |
| Artifact | Deterministic file under `output/data/`, `output/reports/`, or `output/figures/` |
| Manuscript consumer | Bound IMRAD fragment or generated evidence table |
| Typed claim evidence | Claim-ledger predicate with explicit field, expected value, tolerance, or list predicate |
| Semantic restriction | Certificate field that catches disagreement, missing evidence, or stale output |
| Validation gate | `validate_outputs`, `validate_manuscript`, `lake build`, or project test |
| Negative control | Test that mutates artifact/config/claim text and proves the gate fails |

## Previously-scoped Majors — now implemented (this pass)

Two MAJOR findings scoped during the 2026-08 review were subsequently implemented
and are now closed. They had been deferred because each was a gate/reproducibility
break that needed a design decision; a later "proceed with all TODO items" pass
made them. Both ship with negative-control tests.

### `OPD-CLEAN-CHECKOUT-1` (closed) — figure-hash gate now defers publish-only transmission bookend PNGs
- **What:** `build_figure_hash_manifest` treated `transmission_integrity_strip.png`
  and `transmission_pairing.png` as always-expected, but nothing in this
  standalone repo emits them (they are publish-time infra artifacts), so a fully
  fresh `output/` could never converge `validate_outputs` — the fixed point
  failed on this gate and cascaded into release-notes/gluing.
- **Fix:** mark these as `_PUBLISH_DEFERRED_IMAGE_PATHS`; a row is `deferred`
  when its bookend is absent on the local tree, and `all_expected_images_present`
  / `all_hashes_present` are computed over the non-deferred declared images
  (registry figures + locally-generated animation). The `_figure_hash_rows_complete`
  validator skips a deferred-absent row but still hard-verifies the bookend when
  present, and the `aggregate_rederivation` rule for `figure_hash_manifest.json`
  re-derives this via `any(deferred, hash+fresh)` per row so a registry row
  without hashes still fails closed. Mirrors the existing `deferred_until_render`
  semantics in `release_bundle_manifest`.
- **Files:** `src/roadmap_tracks/integration_audit_artifacts.py`,
  `src/gates/aggregate_rederivation.py`,
  `tests/gates/test_output_gates.py` (+ new deferral negative/positive control).

### `OPD-GATE-VACUOUS-PASS-1` (closed) — selected validation path no longer vacuously passes simulation invariants
- **What:** `_validate_outputs_selected` returned `True` for
  `simulation_invariants_all_pass` on a missing/empty `simulation` block
  (`all(()) == True`), a data-integrity break against the repo's fail-closed law.
- **Fix:** the selected path now returns `False` unless `invariants.json` exists,
  carries a non-empty `simulation` block, and every row passes — mirroring the
  full path's `if sim:` guard.
- **Files:** `src/gates/output_checks.py`,
  `tests/gates/test_output_gates.py` (+ negative control covering empty block,
  failing row, and missing file).

## Docs-deep review (2026-08-02)

Mega-deep documentation pass over the full docs tree (240 tracked markdown
files), cross-checked against the live tree (manifests, configs, script flags,
Lean theorems, metadata). Method + full findings: `REVIEW_LOG_2026-08-02.md`.
Severity guide: **Minor** = typo / broken link / wrong path / formatting;
**Medium** = stale section rewrite, ledger update, cross-file inconsistency;
**Major** = cross-cutting claim that was wrong in several docs at once.

### Completed (this pass)

- **MAJOR `OPD-DOCS-1`** — Documented producer order contradicted
  `docs/manuscript/config.yaml`: three pages listed `generate_firstprinciples.py`
  before the validation spine / toy sweep and `generate_method_inventory.py`
  as a pipeline stage. Reordered to the declared `analysis.scripts` exactly
  and moved method-inventory out of the chain (README.md,
  `docs/architecture/pipeline.md`, `docs/reference/rendering-reproducibility.md`).
  ✓ commit `3e09402`
- **MAJOR `OPD-DOCS-2`** — Appendix coverage claims overstated the manifest:
  `appendix_full_sheaf` binds 22 of 33 registry tracks, not "all registered
  fragment track types" / "the full proof row except `layers`"; `layers` binds
  in `methods_sheaf` and the Lean/GNN/ontology/model-checking/animation tracks
  in `results_invariants`. Corrected in AGENTS.md, README.md,
  `docs/manuscript/guides/section-guide.md` (supplement feeding-track lists marked
  representative), `docs/architecture/sheaf-compose-contract.md`.
  ✓ commit `0b744d7`
- **MAJOR `OPD-DOCS-3`** — Bibliography count drift: docs claimed 117 entries;
  `docs/manuscript/references.bib` holds 133 (volatile). Replaced snapshot counts
  with the live `grep -c '^@' docs/manuscript/references.bib` verification
  (`docs/manuscript/guides/citation-map.md`, `docs/manuscript/guides/README.md`); the
  deep-review ledger keeps 117 as a review-time fact, qualified.
  ✓ commit `e544747`
- **MEDIUM `OPD-DOCS-4`** — Dead template-relative links in the public
  standalone checkout (AGENTS.md parent docs + decision-records reference,
  `docs/manuscript/SYNTAX.md` overlay pointer). Reworded as descriptive references
  to the sibling `template` checkout. ✓ commit `ad05833`
- **MEDIUM `OPD-DOCS-5`** — Ledger staleness: the critical-review DOI row
  claimed empty DOI fields while `docs/manuscript/config.yaml` carries populated
  DOIs and v1.0.2 is released; flipped DEFERRED → LANDED (2026-08-02) per the
  ledger's own maintenance note with verified evidence (tags, resolving DOIs,
  metadata surfaces). ✓ commit `16ad4a1`
- **MEDIUM `OPD-DOCS-6`** — Sibling-template return paths never resolved
  (`cd ../projects/working/...` after entering `../../../template`); the linked
  copy lives at `projects/working/...` inside the template checkout. Fixed in
  `docs/reproducibility/rendering.md` and
  `docs/reference/rendering-reproducibility.md`. ✓ commit `ad05833`
- **MINOR `OPD-DOCS-7`** — Wrong module/artifact paths: `docs/manuscript/variables.py`
  → `src/manuscript/variables.py`; `gnn/concordance.py` →
  `src/gnn/concordance.py`; `src/gates/aggregate_rules.py` →
  `src/gates/aggregate_rederivation.py`; `figures/parallel_convergence.png` →
  `output/figures/...`; lean module list missing `InformationIdentity.lean`.
  ✓ commit `ea0e345`
- **MINOR `OPD-DOCS-8`** — Registry/metadata gaps: `gnn/README.md` omitted
  `graph_world.gnn.md`; `.aii/config.yaml` carried a `.svg` badge suffix in the
  DOI value; glossary heading "Reverse / forward KL" slugged differently under
  pandoc vs GitHub (renamed to "Reverse and forward KL"; faq anchor updated).
  ✓ commit `ab72197`
- **MINOR `OPD-DOCS-9`** — Hard-coded generated measurements in
  `docs/reference/notation-supplement.md` (teacher/student entropy 0.247/0.347,
  signal 6.28 nats) violated the no-snapshot-numbers rule; now cites the
  producing artifact `output/data/firstprinciples/classroom.json` + token
  names. ✓ commit `16ad4a1`

### Open / deferred

- `ISA.md` historical session records (Run-9..14) left as written — they are a
  dated system-of-record; only the D1 module path (a live-repo fact) was
  corrected.
- `docs/models/*.md` artifact tables keep `output/`-relative shorthand
  (`data/...`, `figures/...`): the table headers explicitly establish the
  `output/` base, so this is deliberate, not drift.
- Full test suite, Lean `lake build`, and PDF render not run this pass (no
  code touched; only docs + metadata). Targeted doc-contract tests pass — see
  `REVIEW_LOG_2026-08-02.md`.
- The gitignored `output/` tree is still not committed, so any check that reads
  it must first run the `chain` arm (`python scripts/gate.py chain`);
  `OPD-CLEAN-CHECKOUT-1` itself is closed above.

## Docs arm on a clean checkout (found 2026-11-12, open)

`python scripts/gate.py docs` fails on a tree without `output/`: nine tracked
documents link to the generated root — `docs/architecture/AGENTS.md:5`,
`docs/architecture/README.md:21`, `docs/development/AGENTS.md:12`,
`docs/development/README.md:39`, `docs/models/AGENTS.md:6`,
`docs/reference/AGENTS.md:13`, `docs/reproducibility/AGENTS.md:13`,
`docs/reproducibility/README.md:36`, `docs/reproducibility/artifacts.md:3` —
and `output/` is gitignored, so it does not exist until the `chain` arm runs.

- **Cause:** `scripts/check_docs_links.py` skips targets under
  `GENERATED_PREFIXES`, which lists `"output/"`, but the resolved relative path
  of the directory link itself is `"output"` with no trailing slash, so
  `is_checkable` returns `True` for it and `broken_links` reports it missing.
  CI runs `docs` before `chain` in the same job (`.github/workflows/ci.yml`),
  so a clean runner fails the docs arm before anything generates `output/`.
- **Fix:** compare the first path part against the generated roots (or test
  `relative.as_posix() + "/"`), and add a negative-control test that a link to
  the generated root is skipped on a tree without `output/`. Owner:
  maintainers; not blocked, kept out of this docs-only refresh.

## Active roadmap

All four rows remain open, and each waits on something outside the committed
code: Mathlib for the real-valued Lean identity (the toolchain is bare lean4
today), an idle host for five consecutive soak runs, and submission time for the
two figure rows. Owner: DAF.

| ID | Area | Remaining improvement | Proving artifact | Gate or predicate | Negative control |
| --- | --- | --- | --- | --- | --- |
| `OPD-LEAN-REAL-IDENTITY-1` | Formal | Promote the Lean witness from the integer chain-rule skeleton to the real-valued `I + H_b(sigma) = log 2` identity. Requires adding Mathlib (real-valued entropy / `Real.log`) to the Lean toolchain. | New Lean theorem over reals | `lake build` + axiom audit clean; bound to the analytical numerical witness | A wrong-definition mutation fails the elaboration gate |
| `AI-TEST-ISOLATION-1` | Test infra | Complete a 5-consecutive-run idle-host soak. `run_test_isolation_soak.py` records repeated deterministic shuffled chunked runs incrementally; `--validate-report --require-complete` verifies seed continuity, failed chunk ids, failed tests, diagnostic completeness, and `complete_soak`. Chain-A stale-trust races are closed; remaining is a clean idle-host completion transcript. | `output/reports/test_isolation_soak.json` | five green consecutive idle-host runs with reported shuffle seeds and `complete_soak: true` | A red shuffled run is reported with its seed and tail, not re-rolled |
| `REVIEW-FIGURE-RELOCATION-1` | Visualization | At venue-submission time, decide whether dense dashboard figures should move to the supplement with simplified main-text replacements. Deliberately deferred because the current paper is an auditable artifact paper. | `figures.yaml` `section_figures` | compose and figure-source gates stay green | Figure lacks source artifact |
| `TMAZE-MATRIX-TABLE-1` | Visualization | At venue-submission time, convert `si_tmaze_model_matrices` into a generated table or move it fully to the supplement. Do not hand-typeset values; bind them to the matrix artifact. | generated table binding + matrix artifact | compose and figure gates stay green | Typeset values diverge from matrix artifact |

`tasks.yaml` is the taskboard metadata surface. `scripts/audit_roadmap_tasks.py`
keeps the open TODO rows, task status/progress, and blocked/deferred semantics in
agreement without making completed proof claims active roadmap work again.

## Live canonical supplemental artifacts

The IDs below are live canonical artifacts. They are intentionally not versioned
`_vN` tracks; future work should deepen these stable surfaces and keep the
promotion rule intact.

| Canonical id | Status | Purpose | Artifact | Manuscript binding | Gate | Negative control |
| --- | --- | --- | --- | --- | --- | --- |
| `proof_dependency_graph` | in_progress | Deepen stable proof dependencies | `output/data/proof_dependency_graph.json` | `methods_lean/proof_dependency_graph.md` | Source-derived proof domains, witness targets and logical edge identity; separate Lean acceptance remains required | Remove an edge and its declared requirement together, or forge a live witness target |
| `state_transition_table` | in_progress | Authenticate finite transitions | `output/data/state_transition_table.json` | `results_invariants/state_transition_table.md` | Exact source-derived state/transition coverage through the shared disk/in-memory validator | Remove a model and its declared coverage together, or alter an actual transition |
| `ablation_sensitivity_report` | in_progress | Bind numerical ablation effects | `output/reports/ablation_sensitivity_report.json` | `results_invariants/ablation_sensitivity_report.md` | Actual numerical joins and current source hashes through the shared validator | Forge a join key, effect, or source hash |
| `release_attestation` | in_progress | Authenticate release evidence | `output/reports/release_attestation.json` | `discussion_outlook/release_attestation.md` | Exactly five companions with current report IDs/counts; consistent red is not release green | Replace a same-count check ID, omit a companion, or turn a failed report green |

## Future sheaf tracks

The proposed ID below is not live. Do not add it to `docs/manuscript/sheaf/tracks.yaml`,
`tracks.yaml`, manuscript fragments, or public claims until the promotion rule is
fully satisfied.

| Proposed id | Purpose | First artifact | First manuscript binding | First gate | Negative control |
| --- | --- | --- | --- | --- | --- |
| `empirical_adapter` | Future-only bridge for real datasets after provenance, licensing, privacy, and typed claim gates exist | `output/data/empirical_adapter_manifest.json` | `discussion_outlook/empirical_adapter.md` | blocked until explicit data gates exist | Empirical claim appears without manifest |

## Blocked scope

The following remain explicitly out of scope until a later plan promotes them
with provenance, licensing/privacy review, typed claim evidence, semantic
restrictions, gates, and negative controls. The falsifiable program for testing
the correspondence at scale is written into the discussion as a future research
direction, not as work to start unilaterally here.

| Blocked area | Why blocked | Required unblock artifact | Required gate | Negative control |
| --- | --- | --- | --- | --- |
| Empirical biological claims | Current artifacts are deterministic toy models, not biological data | `output/data/empirical_adapter_manifest.json` | scope-boundary and claim-ledger gates | Empirical result prose without manifest fails |
| Private or restricted data | This exemplar is public and self-contained | `output/reports/data_provenance_audit.json` | provenance and license validator | Private path or unlicensed source passes |
| Network-dependent research | Pipeline must remain locally reproducible | `output/reports/offline_reproducibility_audit.json` | offline pipeline gate | Network call required for core pipeline |
| LLM-generated evidence | Claims must come from generated local artifacts, not opaque model output | `output/reports/evidence_source_audit.json` | evidence registry and claim-ledger gates | LLM-only claim passes evidence audit |
| Non-toy model claims | Current validation covers finite pedagogical examples only | `output/reports/model_scope_audit.json` | scope-boundary validator | Non-toy generalization appears in results |

## Suggested order

1. Keep this roadmap limited to remaining work; completed live tracks belong in
   README, AGENTS, registries, generated outputs, and tests.
2. Regenerate `output/` with the `chain` arm before trusting generated evidence.
   Retain the authorized absent-only deferral for exactly
   `transmission_integrity_strip.png` and `transmission_pairing.png`; present
   bytes are still authenticated. Structural production and strict release
   acceptance are distinct obligations; missing observations remain red.
3. Deepen canonical semantic/dependency/provenance/evidence-field rows before
   adding another live track.
4. Prefer finite toy evidence, negative controls, and typed claim predicates
   over broader prose claims.
5. Leave `empirical_adapter` blocked until the unblock artifacts and gates above
   exist and fail closed.
