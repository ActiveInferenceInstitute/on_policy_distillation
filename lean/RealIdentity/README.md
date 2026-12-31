# Qualifying the real entropy identity

[RealIdentity.lean](RealIdentity.lean) is a candidate for
`OPD-LEAN-REAL-IDENTITY-1`. The [active roadmap](../../TODO.md) remains open.
The [default package](../README.md) still checks its finite integer witnesses.

For a finite real coupling, write $p=1/(1+\exp(-\lambda))$. The symmetric
joint places $p/2$ on each diagonal cell and $(1-p)/2$ on each off-diagonal
cell. Each product-of-marginals cell has mass $1/4$. The candidate expands
mutual information directly from these four KL contributions. It then adds
the binary entropy and simplifies using the logarithm product law.
The statement concerns this binary joint only.

## Run the optional check

Use the [pinned Lean toolchain](lean-toolchain) installed under Elan and
prepare all nine [locked dependencies](lake-manifest.json) separately on
an authorized build host. Each `.lake/packages/<name>` must be a clean,
independent Git checkout with the exact locked origin and commit. Prepare
dependencies in fresh storage. Lake can switch revisions, change remotes
and remove local files during ordinary dependency resolution. Never point
it at a shared checkout or a directory containing work to preserve.

The gate refuses package overrides, linked dependencies, unexpected
configuration bytes, changes to tracked files and untracked source files.
It copies only verified tracked regular files into a disposable build
directory and supplies those private paths to the installed Lake. The
locked Batteries revision has one documentation alias, `docs/README.md`.
The gate checks its Git mode and blob ID and requires the exact link text
`../README.md`. It skips the alias without following or copying it and
verifies the root `README.md` like any other regular file. All other tracked
links fail preparation.

The gate sets `LEAN_NUM_THREADS=4` for the private Lake process.
The build excludes existing Git stores and build caches. Allow space and
time for a fresh source build. Keep the main Lake package independent.

From the repository root, run the [normal artifact chain](../../docs/development/gate.md)
to generate `output/data/parameter_sweep.csv` and
`output/data/analytical_observable_sweep.json`. Then run

```bash
uv run --locked --extra dev python scripts/gate.py real-identity
```

The [gate](../../src/gates/real_identity.py) builds the optional library,
elaborates the source with an expanded statement check, audits the named
declarations with `#print axioms`, and requires the entropy sign mutation to
fail in the final proof. It rechecks the saved analytical grid against the
closed form and independently enumerated joint. A successful invocation
writes `output/reports/lean_real_identity.json` with the nine dependency
revisions, input hashes and numerical residuals. When a receipt changes,
the previous version stays beside it with a unique `.previous` suffix.
Keep the receipt with the exact sources and generated inputs. An earlier
receipt cannot qualify a later change or failed run.

Do not promote this candidate to the manuscript or the default proof
inventory before reviewing all four checks.
