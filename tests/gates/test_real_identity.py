"""Controls for the optional real-valued Lean qualification, independent of a Mathlib installation."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from gates import real_identity
from orchestration.analysis import write_parameter_sweep
from roadmap_tracks.toy_sweep import build_analytical_observable_sweep


def test_optional_gate_needs_prepared_mathlib(project_root: Path, tmp_path: Path) -> None:
    package = Path("lean/RealIdentity")
    (tmp_path / package).mkdir(parents=True)
    lock = package / "lake-manifest.json"
    (tmp_path / lock).write_bytes((project_root / lock).read_bytes())
    with pytest.raises(FileNotFoundError, match="prepare the pinned Mathlib package"):
        real_identity.qualify_real_identity(tmp_path)
    assert not (tmp_path / "output/reports/lean_real_identity.json").exists()


def _package_files(project_root: Path, tmp_path: Path) -> Path:
    """Populate the small public configuration, without installing any dependency."""
    package = tmp_path / "lean/RealIdentity"
    package.mkdir(parents=True)
    for name in (*real_identity._CONFIG_SHA256, "RealIdentity.lean"):
        (package / name).write_bytes((project_root / "lean/RealIdentity" / name).read_bytes())
    mathlib = package / ".lake/packages/mathlib"
    mathlib.mkdir(parents=True)
    (mathlib / "Mathlib.lean").write_text("-- source placeholder\n", encoding="utf-8")
    return package


def test_missing_transitive_package_fails_before_tools(project_root: Path, tmp_path: Path) -> None:
    package = _package_files(project_root, tmp_path)
    mathlib = package / ".lake/packages/mathlib"
    (mathlib / ".git").mkdir()
    (mathlib / "lakefile.lean").write_text("import Lake\n", encoding="utf-8")
    existing = mathlib / "local-notes"
    existing.write_text("preserve", encoding="utf-8")
    with pytest.raises(ValueError, match="missing or linked dependency: plausible"):
        real_identity.qualify_real_identity(tmp_path)
    assert existing.read_text(encoding="utf-8") == "preserve"
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize("damage", ["override", "revision", "missing", "source", "directory", "config", "pin"])
def test_preflight_rejects_changed_resolution(project_root: Path, tmp_path: Path, damage: str) -> None:
    package = _package_files(project_root, tmp_path)
    lock = package / "lake-manifest.json"
    manifest = json.loads(lock.read_bytes())
    if damage == "override":
        (package / ".lake/package-overrides.json").write_text("{}", encoding="utf-8")
    elif damage in ("config", "pin"):
        path = package / ("lakefile.lean" if damage == "config" else "lean-toolchain")
        path.write_text("different", encoding="utf-8")
    else:
        if damage == "revision":
            manifest["packages"][-1]["rev"] = "0" * 40
        elif damage == "missing":
            manifest["packages"].pop()
        elif damage == "source":
            manifest["packages"][1]["type"] = "path"
        else:
            manifest["packagesDir"] = "../shared"
        lock.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="override|reviewed package pin"):
        real_identity.qualify_real_identity(tmp_path)


def test_locked_identities_reject_other_heads_origins_and_dirty_sources(project_root: Path) -> None:
    manifest = json.loads((project_root / "lean/RealIdentity/lake-manifest.json").read_bytes())
    assert len(manifest["packages"]) == 9
    for entry in manifest["packages"]:
        evidence = {"head": entry["rev"], "origin": entry["url"], "status": ""}
        real_identity._check_identity(entry, **evidence)
        for damage in (
            {"head": "0" * 40},
            {"origin": "file:///shared"},
            {"status": " M tracked.lean"},
            {"status": "M  staged.lean"},
            {"status": "?? untracked.lean"},
        ):
            with pytest.raises(ValueError, match=entry["name"]):
                real_identity._check_identity(entry, **{**evidence, **damage})


def test_private_build_copies_only_verified_source_bytes(tmp_path: Path) -> None:
    source = tmp_path / "prepared"
    target = tmp_path / "private"
    (source / ".lake").mkdir(parents=True)
    (source / ".lake/cached.olean").write_bytes(b"cached")
    (source / "local-notes").write_bytes(b"untracked")
    blob = b"-- pinned source\n"
    oid = hashlib.sha1(f"blob {len(blob)}\0".encode() + blob).hexdigest()
    tree = f"100644 blob {oid}\tPinned.lean\0"
    path = source / "Pinned.lean"
    path.write_bytes(blob)
    real_identity._copy_tracked_sources(source.resolve(), target, tree)
    assert list(target.iterdir()) == [target / "Pinned.lean"]
    assert (target / "Pinned.lean").read_bytes() == blob
    (target / "Pinned.lean").write_bytes(b"only the copy")
    assert path.read_bytes() == blob
    path.write_bytes(b"local change")
    with pytest.raises(ValueError, match="modified source"):
        real_identity._copy_tracked_sources(source.resolve(), tmp_path / "other", tree)
    assert not (tmp_path / "other").exists()


_BATTERIES_LINK = "120000 blob 32d46ee883b58d6a383eed06eb98f33aa6530ded\tdocs/README.md\0"


@pytest.fixture
def batteries_source(project_root: Path, tmp_path: Path) -> tuple[Path, str]:
    lock = json.loads((project_root / "lean/RealIdentity/lake-manifest.json").read_bytes())
    revision = next(entry["rev"] for entry in lock["packages"] if entry["name"] == "batteries")
    source = tmp_path.resolve() / "batteries"
    (source / "docs").mkdir(parents=True)
    (source / "docs/README.md").symlink_to("../README.md")
    return source, revision


def test_batteries_skips_only_the_verified_alias(batteries_source: tuple[Path, str], tmp_path: Path) -> None:
    source, revision = batteries_source
    target = tmp_path / "private"
    readme = source / "README.md"
    readme.write_bytes(b"root readme\n")
    oid = hashlib.sha1(b"blob 12\0root readme\n").hexdigest()
    tree = _BATTERIES_LINK + f"100644 blob {oid}\tREADME.md\0"
    real_identity._copy_tracked_sources(source, target, tree, revision=revision)
    assert list(target.iterdir()) == [target / "README.md"]
    assert (target / "README.md").read_bytes() == readme.read_bytes()
    assert (source / "docs/README.md").is_symlink()
    readme.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="modified source"):
        real_identity._copy_tracked_sources(source, tmp_path / "other", tree, revision=revision)


@pytest.mark.parametrize("damage", ["normalized", "outside", "loop", "regular", "missing", "linked_parent"])
def test_batteries_requires_exact_link_on_disk(batteries_source: tuple[Path, str], tmp_path: Path, damage: str) -> None:
    source, revision = batteries_source
    link = source / "docs/README.md"
    if damage == "linked_parent":
        link.parent.rename(source / "other")
        link.parent.symlink_to("other", target_is_directory=True)
    else:
        link.unlink()
        if damage == "regular":
            link.write_bytes(b"../README.md")
        elif damage != "missing":
            link.symlink_to({"normalized": ".././README.md", "outside": "../../README.md", "loop": "README.md"}[damage])
    with pytest.raises(ValueError, match="unexpected Batteries documentation link"):
        real_identity._copy_tracked_sources(source, tmp_path / "private", _BATTERIES_LINK, revision=revision)
    assert not (tmp_path / "private").exists()


def test_batteries_link_requires_exact_tree_and_pin(batteries_source: tuple[Path, str], tmp_path: Path) -> None:
    source, revision = batteries_source
    target = tmp_path / "private"
    (source / "docs/Other.md").symlink_to("../README.md")
    for tree in (
        _BATTERIES_LINK.replace("32d46ee8", "00000000"),
        _BATTERIES_LINK.replace("120000", "100644"),
        _BATTERIES_LINK.replace("blob", "tree"),
        _BATTERIES_LINK.replace("docs/", "docs/./"),
        _BATTERIES_LINK + _BATTERIES_LINK.replace("README.md", "Other.md"),
    ):
        with pytest.raises(ValueError, match="unsupported or linked source|unexpected Batteries documentation link"):
            real_identity._copy_tracked_sources(source, target, tree, revision=revision)
    for wrong_revision in (None, "0" * 40):
        with pytest.raises(ValueError, match="unsupported or linked source"):
            real_identity._copy_tracked_sources(source, target, _BATTERIES_LINK, revision=wrong_revision)
    other = source.rename(source.with_name("mathlib"))
    with pytest.raises(ValueError, match="unsupported or linked source"):
        real_identity._copy_tracked_sources(other, target, _BATTERIES_LINK, revision=revision)
    assert not target.exists()


@pytest.mark.parametrize("name", ["coupling.py", "joint_dist.py"])
def test_joint_implementation_is_bound_to_receipt(tmp_path: Path, name: str) -> None:
    for relative in real_identity._INPUTS:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"before")
    key = f"src/analytical/{name}"
    before = real_identity._inputs(tmp_path)
    (tmp_path / key).write_bytes(b"after")
    after = real_identity._inputs(tmp_path)
    assert [key for key in before if before[key] != after[key]] == [key]


def test_publication_preserves_prior_receipt_and_rejects_links(tmp_path: Path) -> None:
    from scripts.check_real_identity import _publish_receipt

    path = tmp_path.resolve() / "reports/identity.json"
    _publish_receipt(path, {"run": 1})
    _publish_receipt(path, {"run": 2})
    (prior,) = path.parent.glob("identity.json.*.previous")
    assert json.loads(prior.read_bytes()) == {"run": 1}
    assert json.loads(path.read_bytes()) == {"run": 2}
    link = path.with_name("linked.json")
    link.symlink_to(prior)
    with pytest.raises(ValueError, match="regular receipt path"):
        _publish_receipt(link, {"run": 3})
    assert link.is_symlink() and json.loads(prior.read_bytes()) == {"run": 1}


def test_wrong_definition_changes_only_entropy(project_root: Path) -> None:
    source = (project_root / "lean/RealIdentity/RealIdentity.lean").read_text(encoding="utf-8")
    wrong = real_identity._mutated_source(source)
    assert "-(p * Real.log p) + (1 - p) * Real.log (1 - p)" in wrong
    assert source.split("def pairKL", 1)[1] == wrong.split("def pairKL", 1)[1]
    with pytest.raises(ValueError, match="unique"):
        real_identity._mutated_source(wrong)


def test_only_the_final_failed_proof_counts_as_mutation_evidence(project_root: Path) -> None:
    source = (project_root / "lean/RealIdentity/RealIdentity.lean").read_text(encoding="utf-8")
    mutation = real_identity._mutated_source(source)
    line = mutation.count("\n", 0, mutation.index("theorem mi_add_binaryEntropy ")) + 2
    diagnostic = f"<stdin>:{line}:77: error: unsolved goals\n⊢ goal"
    failure = subprocess.CalledProcessError
    assert real_identity._mutation_rejected(mutation, failure(1, "lean", output=diagnostic))
    earlier = "<stdin>:4:3: error: earlier failure\n" + "x" * 2000
    completed = subprocess.CompletedProcess(["lean"], 1, stdout=earlier, stderr=diagnostic)
    with pytest.raises(subprocess.CalledProcessError) as caught:
        real_identity._lake_output(completed)
    assert earlier in caught.value.output
    assert not real_identity._mutation_rejected(mutation, caught.value)
    for code, output in [
        (2, diagnostic),
        (1, "<stdin>:1:3: error: unsolved goals"),
        (1, diagnostic + "\n<stdin>:4:3: error: unknown tactic"),
        (1, "Other.lean:4:3: error: unrelated failure\n" + diagnostic),
        (1, "error: failed to load toolchain\n" + diagnostic),
        (1, diagnostic.replace("unsolved goals", "unknown identifier")),
        (1, "package unavailable"),
    ]:
        assert not real_identity._mutation_rejected(mutation, failure(code, "lean", output=output))


def test_axiom_audit_rejects_absent_duplicate_and_untrusted_evidence() -> None:
    first, second, theorem = real_identity._DECLARATIONS
    lines = [
        f"'{first}' does not depend on any axioms",
        f"'{second}' depends on axioms: [propext]",
        f"'{theorem}' depends on axioms: [propext, Classical.choice, Quot.sound]",
    ]
    output = "\n".join(lines)
    assert real_identity._checked_axioms(output)[theorem] == ["Classical.choice", "Quot.sound", "propext"]
    for bad in ("", lines[0], output + "\n" + lines[-1], output.replace("Quot.sound", "sorryAx")):
        with pytest.raises(ValueError):
            real_identity._checked_axioms(bad)


@pytest.mark.parametrize("damage", ["missing", "reordered", "forged_mi", "nonfinite", "entropy"])
def test_real_identity_requires_both_numerical_routes(tmp_path: Path, damage: str) -> None:
    csv = write_parameter_sweep(tmp_path)
    sweep = build_analytical_observable_sweep(tmp_path)
    observable = csv.with_name("analytical_observable_sweep.json")
    observable.write_text(json.dumps(sweep), encoding="utf-8")
    witness = real_identity._numerical_witness(tmp_path)
    lines = csv.read_text(encoding="utf-8").splitlines()
    assert witness["grid_points"] == len(lines) - 1
    assert witness["max_abs_residual"] < 1e-12
    if damage == "missing":
        lines.pop()
    elif damage == "reordered":
        lines[1], lines[2] = lines[2], lines[1]
    elif damage == "forged_mi":
        lines[1] = "0,0.5,0.5"
    elif damage == "nonfinite":
        lines[1] = "0,nan,0"
    elif damage == "entropy":
        next(r for r in sweep["rows"] if r["observable"] == "conditional_policy_entropy")["empirical"] = 0.0
        observable.write_text(json.dumps(sweep), encoding="utf-8")
    csv.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        real_identity._numerical_witness(tmp_path)
