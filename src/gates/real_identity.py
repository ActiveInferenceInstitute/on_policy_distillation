"""Optional Mathlib qualification of the symmetric binary information identity."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path

from analytical.bernoulli_toy import empirical_mutual_information, ising_mutual_information
from analytical.hyperparameters import lambda_grid
from analytical.sweep_io import read_parameter_sweep
from gates.lean import _AXIOM_WHITELIST

_PACKAGE = Path("lean/RealIdentity")
# Pin the *complete* reviewed resolution, including the transitive dependency
# names, URLs, source kinds, directories, revisions and toolchain. A lock edit
# must be reviewed here too, before any of its paths or commands are used.
_CONFIG_SHA256 = {
    "lake-manifest.json": "f81ad52e027e2610b6f2404660fda7b462a3e351ca68df6a14fb938a106e256d",
    "lakefile.lean": "2d6a2dd9e680d13fd974e84e7ccebd6469a18d1c9fe20c8b52cbc242a7d5ab7a",
    "lean-toolchain": "ca5f1f601d34c49079e38d7e7041eb0f2a9c227fbc1df0f404820069a052330c",
}
_DECLARATIONS = tuple(
    f"OnPolicyDistillation.RealIdentity.{name}" for name in ("sigma_bounds", "pairKL_eq", "mi_add_binaryEntropy")
)
_INPUTS = (
    "lean/RealIdentity/RealIdentity.lean",
    "lean/RealIdentity/lean-toolchain",
    "lean/RealIdentity/lakefile.lean",
    "lean/RealIdentity/lake-manifest.json",
    "scripts/check_real_identity.py",
    "src/gates/real_identity.py",
    "src/gates/lean.py",
    "src/analytical/bernoulli_toy.py",
    "src/analytical/coupling.py",
    "src/analytical/free_energy.py",
    "src/analytical/hyperparameters.py",
    "src/analytical/joint_dist.py",
    "src/analytical/sweep_io.py",
    "src/orchestration/analysis.py",
    "src/roadmap_tracks/toy_sweep.py",
    "output/data/parameter_sweep.csv",
    "output/data/analytical_observable_sweep.json",
)

# Type-check the full expression separately so that changing a definition or
# weakening the theorem cannot leave an unrelated proof under the same name.
_STATEMENT = """
example (lam : ℝ) :
    let p : ℝ := 1 / (1 + Real.exp (-lam))
    (2 * ((p / 2) * Real.log ((p / 2) / (1 / 4))) +
     2 * (((1 - p) / 2) * Real.log (((1 - p) / 2) / (1 / 4)))) +
    (-(p * Real.log p) - (1 - p) * Real.log (1 - p)) = Real.log 2 :=
  OnPolicyDistillation.RealIdentity.mi_add_binaryEntropy lam
"""


def _numerical_witness(root: Path) -> dict:
    """Bind both saved routes and the conditional entropy to the full live grid."""
    from roadmap_tracks.toy_sweep import build_analytical_observable_sweep

    data = root / "output/data"
    sweep = read_parameter_sweep(data / "parameter_sweep.csv")
    observables = json.loads((data / "analytical_observable_sweep.json").read_text(encoding="utf-8"))
    if observables != build_analytical_observable_sweep(root):
        raise ValueError("analytical observable sweep is stale or inconsistent")
    entropy = [r for r in observables["rows"] if r["observable"] == "conditional_policy_entropy"]
    grid = lambda_grid()
    if not grid or [r["lambda"] for r in sweep] != grid or [r["lambda"] for r in entropy] != grid:
        raise ValueError("incomplete or reordered numerical witness")
    residuals = []
    for lam, row, h in zip(grid, sweep, entropy, strict=True):
        closed, joint = row["closed_form_mi"], row["empirical_mi"]
        residuals.extend(
            [
                abs(closed - ising_mutual_information(lam)),
                abs(joint - empirical_mutual_information(lam)),
                abs(closed - joint),
                abs(closed + h["closed_form"] - math.log(2)),
                abs(joint + h["empirical"] - math.log(2)),
            ]
        )
    if not all(math.isfinite(x) and x <= 1e-12 for x in residuals):
        raise ValueError("numerical information identity does not hold on the saved grid")
    return {"grid_points": len(grid), "max_abs_residual": max(residuals)}


def _checked_axioms(output: str) -> dict[str, list[str]]:
    """Require exactly one foundational-only axiom result per declaration."""
    result = {}
    for name in _DECLARATIONS:
        lines = re.findall(
            rf"^'{re.escape(name)}' (does not depend on any axioms|depends on axioms:\s*\[[^\]]*\])\s*$",
            output,
            re.MULTILINE,
        )
        if len(lines) != 1:
            raise ValueError(f"missing or duplicate axiom result for {name}")
        names = lines[0].partition("[")[2].removesuffix("]")
        axioms = sorted(item.strip() for item in names.split(",")) if names else []
        if set(axioms) - _AXIOM_WHITELIST:
            raise ValueError(f"unexpected axiom for {name}")
        result[name] = axioms
    return result


def _mutated_source(source: str) -> str:
    """Reverse the second entropy sign, leaving the proof unchanged."""
    term = " - (1 - p) * Real.log (1 - p)"
    if source.count(term) != 1:
        raise ValueError("expected a unique binary entropy mutation site")
    return source.replace(term, " + (1 - p) * Real.log (1 - p)")


def _mutation_rejected(source: str, error: subprocess.CalledProcessError) -> bool:
    """Only an unresolved final theorem counts, never a syntax or toolchain failure."""
    start = source.index("theorem mi_add_binaryEntropy ")
    first = source.count("\n", 0, start) + 1
    end = source.count("\n", 0, source.index("end OnPolicyDistillation.RealIdentity", start)) + 1
    diagnostics = [line for line in (error.output or "").splitlines() if re.search(r"(?:^|\s)error:", line)]
    if error.returncode != 1 or len(diagnostics) != 1:
        return False
    match = re.fullmatch(r"<stdin>:(\d+):\d+: error: unsolved goals", diagnostics[0])
    return match is not None and first <= int(match[1]) < end


def _inputs(root: Path) -> dict[str, str]:
    """Hash the precise source, lock and numerical evidence bytes."""
    return {path: hashlib.sha256((root / path).read_bytes()).hexdigest() for path in _INPUTS}


def _locked_packages(package: Path) -> list[dict]:
    """Reject alternate resolutions and incomplete preparation before running any tools."""
    packages = package / ".lake/packages"
    if not (packages / "mathlib/Mathlib.lean").is_file():
        raise FileNotFoundError("prepare the pinned Mathlib package in lean/RealIdentity before qualification")
    for name in ("LAKE_PKG_URL_MAP", "LAKE_PACKAGES", "LEAN_PATH", "LEAN_SRC_PATH", "ELAN_TOOLCHAIN"):
        if os.environ.get(name):
            raise ValueError(f"remove the {name} override before qualification")
    for override in (package / ".lake/package-overrides.json", package / "lakefile.toml"):
        if override.exists() or override.is_symlink():
            raise ValueError("unexpected Lake package override or alternate configuration")
    config = {}
    for name, digest in _CONFIG_SHA256.items():
        path = package / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"expected a regular {name}")
        config[name] = path.read_bytes()
        if hashlib.sha256(config[name]).hexdigest() != digest:
            raise ValueError(f"{name} differs from the reviewed package pin")
    entries = json.loads(config["lake-manifest.json"])["packages"]
    for entry in entries:
        directory = packages / entry["name"]
        if not directory.is_dir() or directory.resolve() != directory:
            raise ValueError(f"missing or linked dependency: {entry['name']}")
        for name in (".git", entry["configFile"]):
            path = directory / name
            if path.is_symlink() or not (path.is_dir() if name == ".git" else path.is_file()):
                raise ValueError(f"missing or linked {entry['name']}/{name}")
        override = directory / ".lake/package-overrides.json"
        if override.exists() or override.is_symlink():
            raise ValueError(f"unexpected package override for {entry['name']}")
    return entries


def _git(directory: Path, *args: str) -> str:
    """Inspect only this checkout, without refreshing its index or fetching objects."""
    result = subprocess.run(
        ["git", "--no-optional-locks", "--no-replace-objects", "-c", "core.fsmonitor=false", *args],
        cwd=directory,
        env={
            "PATH": os.environ["PATH"],
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_TERMINAL_PROMPT": "0",
        },
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=60,
        check=False,
    )
    if result.returncode:
        raise ValueError(f"cannot verify the prepared {directory.name} checkout")
    return result.stdout.decode("utf-8").rstrip("\n")


def _check_identity(entry: dict, *, head: str, origin: str, status: str) -> None:
    """Require the locked commit and origin and a clean index and working tree."""
    if head != entry["rev"] or origin != entry["url"] or status:
        raise ValueError(f"{entry['name']} differs from its lock or has local changes")


def _check_preparation(package: Path) -> list[dict]:
    """Inspect all nine repositories before Lake can materialize any dependency."""
    entries = _locked_packages(package)
    for entry in entries:
        directory = package / ".lake/packages" / entry["name"]
        if _git(directory, "rev-parse", "--show-toplevel") != str(directory):
            raise ValueError(f"wrong checkout root for {entry['name']}")
        _check_identity(
            entry,
            head=_git(directory, "rev-parse", "--verify", "HEAD^{commit}"),
            origin=_git(directory, "remote", "get-url", "--all", "origin"),
            status=_git(directory, "status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none"),
        )
    return entries


def _copy_tracked_sources(directory: Path, destination: Path, tree: str, *, revision: str | None = None) -> None:
    """Copy only regular, byte-verified Git blobs, never a checkout or its caches."""
    if not tree or not tree.endswith("\0"):
        raise ValueError(f"empty or truncated source tree for {directory.name}")
    for record in tree[:-1].split("\0"):
        metadata, name = record.split("\t", 1)
        mode, kind, oid = metadata.split()
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts or ".git" in relative.parts or ".lake" in relative.parts:
            raise ValueError("unexpected source path in locked dependency")
        source = directory / relative
        # WHY: This Batteries revision has one documentation alias. Check its raw
        # link text without resolving it. The root README is verified separately.
        if (
            directory.name == "batteries"
            and revision == "66e469188fe07963e5cf666c7d4433f45b8131c5"
            and name == "docs/README.md"
        ):
            if (
                metadata != "120000 blob 32d46ee883b58d6a383eed06eb98f33aa6530ded"
                or any(parent.is_symlink() for parent in reversed(source.parents))
                or not source.is_symlink()
                or os.readlink(source) != "../README.md"
            ):
                raise ValueError("unexpected Batteries documentation link")
            continue
        if kind != "blob" or mode not in ("100644", "100755") or source.resolve() != source:
            raise ValueError(f"unsupported or linked source in {directory.name}")
        actual = source.stat().st_mode
        if not stat.S_ISREG(actual) or bool(actual & stat.S_IXUSR) != (mode == "100755"):
            raise ValueError(f"unexpected source mode in {directory.name}")
        content = source.read_bytes()
        # Compare to the pinned tree even for assume-unchanged or skip-worktree entries.
        if hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest() != oid:
            raise ValueError(f"modified source in {directory.name}")
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(content)
        if mode == "100755":
            target.chmod(0o755)


def _lake(package: Path, *args: str, source: str | None = None) -> str:
    """Run only the installed pinned Lake in the private source snapshot."""
    toolchain = (package / "lean-toolchain").read_text(encoding="utf-8").strip()
    elan = Path(os.environ.get("ELAN_HOME", Path.home() / ".elan")).resolve()
    binary = elan / "toolchains" / toolchain.replace("/", "--").replace(":", "---") / "bin"
    if not all((binary / tool).is_file() for tool in ("lake", "lean")):
        raise FileNotFoundError(f"install {toolchain} before qualification")
    proc = subprocess.run(
        [str(binary / "lake"), "--no-cache", "--no-ansi", "--packages=verified-packages.json", *args],
        cwd=package,
        env={
            "PATH": str(binary) + os.pathsep + os.defpath,
            "HOME": str(package),
            "TMPDIR": str(package),
            "LAKE_CACHE_DIR": "",
            "LEAN_NUM_THREADS": "4",
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_CEILING_DIRECTORIES": str(package.parent),
        },
        text=True,
        capture_output=True,
        input=source,
        check=False,
    )
    return _lake_output(proc)


def _lake_output(proc: subprocess.CompletedProcess[str]) -> str:
    """Retain both diagnostic streams in full until the CLI formats a failure."""
    output = proc.stdout + "\n" + proc.stderr
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, proc.args, output=output)
    return output


def _snapshot(package: Path, work: Path, entries: list[dict], inputs: dict[str, str]) -> None:
    """Bind the original lock to private path dependencies with no shared Git stores."""
    for name in (*_CONFIG_SHA256, "RealIdentity.lean"):
        path = package / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"expected a regular {name}")
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        if digest != inputs[(_PACKAGE / name).as_posix()] or digest != _CONFIG_SHA256.get(name, digest):
            raise ValueError(f"{name} changed during preparation")
        (work / name).write_bytes(content)
    local = []
    for entry in entries:
        relative = Path(".lake/packages") / entry["name"]
        directory = package / relative
        tree = _git(directory, "ls-tree", "-rz", "--full-tree", entry["rev"])
        _copy_tracked_sources(directory, work / relative, tree, revision=entry["rev"])
        if not (work / relative / entry["configFile"]).is_file():
            raise ValueError(f"missing locked configuration for {entry['name']}")
        fields = {k: entry[k] for k in ("name", "scope", "inherited", "configFile", "manifestFile")}
        local.append({**fields, "type": "path", "dir": relative.as_posix(), "copy": False})
    # Never ask Lake to materialize a Git dependency, even in the disposable
    # build. Its normal resolution can change remotes, check out and clean.
    overrides = {"version": "1.3.0", "packages": local}
    (work / "verified-packages.json").write_text(json.dumps(overrides), encoding="utf-8")


def _qualify_snapshot(work: Path) -> tuple[str, dict[str, list[str]]]:
    """Build and audit the theorem, requiring the specific rejected mutation."""
    source = (work / "RealIdentity.lean").read_text(encoding="utf-8")
    mutation = _mutated_source(source)
    version = _lake(work, "env", "lean", "--short-version").strip()
    pin = (work / "lean-toolchain").read_text(encoding="utf-8").strip()
    if pin != f"leanprover/lean4:v{version}":
        raise ValueError("Lean version disagrees with the package pin")
    _lake(work, "build", "RealIdentity")
    audit = source + "\nset_option format.width 1000\n" + _STATEMENT
    audit += "\n".join(f"#print axioms {name}" for name in _DECLARATIONS) + "\n"
    axioms = _checked_axioms(_lake(work, "env", "lean", "--stdin", source=audit))
    try:
        _lake(work, "env", "lean", "--stdin", source=mutation)
    except subprocess.CalledProcessError as exc:
        if not _mutation_rejected(mutation, exc):
            raise ValueError("mutation failed for an unexpected reason") from exc
    else:
        raise ValueError("Lean accepted the wrong entropy definition")
    return version, axioms


def qualify_real_identity(root: Path) -> dict:
    """Issue a receipt only after the build, statement, axiom, mutation and numerical checks pass."""
    root = root.resolve()
    package = root / _PACKAGE
    entries = _check_preparation(package)
    revisions = {entry["name"]: entry["rev"] for entry in entries}
    inputs = _inputs(root)
    numerical = _numerical_witness(root)
    with tempfile.TemporaryDirectory(prefix="opd-real-identity-", dir=package / ".lake") as temporary:
        work = Path(temporary).resolve()
        _snapshot(package, work, entries, inputs)
        if _inputs(root) != inputs or _check_preparation(package) != entries:
            raise ValueError("identity inputs changed during preparation")
        version, axioms = _qualify_snapshot(work)
    if _inputs(root) != inputs or _check_preparation(package) != entries:
        raise ValueError("identity inputs changed during qualification")
    return {
        "schema": "on_policy_distillation.real_identity.v1",
        "theorem": _DECLARATIONS[-1],
        "lean_version": version,
        "mathlib_rev": revisions["mathlib"],
        "dependency_revisions": revisions,
        "axioms": axioms,
        "entropy_sign_mutation": "rejected",
        "numerical_witness": numerical,
        "input_sha256": inputs,
    }
