"""Documentation contract checks for reproducibility-facing references."""

from __future__ import annotations

import importlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

from visualizations.figure_registry import load_figure_registry

DOC_CONTRACT_SUFFIXES = {".bib", ".lean", ".md", ".py", ".toml", ".yaml", ".yml"}
DOC_FILENAMES = {"AGENTS.md", "README.md"}
IGNORED_DIR_NAMES = {
    ".benchmarks",
    ".git",
    ".lake",
    ".pytest_cache",
    ".venv",
    "__pycache__",
    "htmlcov",
    "output",
}


def _ignored_repo_path(path: Path, project_root: Path) -> bool:
    rel = path.relative_to(project_root)
    return any(part in IGNORED_DIR_NAMES or part.endswith(".egg-info") for part in rel.parts)


def _repo_doc_contract_dirs(project_root: Path) -> list[Path]:
    required: set[Path] = set()
    for path in project_root.rglob("*"):
        if not path.is_file() or _ignored_repo_path(path, project_root):
            continue
        if path.name in DOC_FILENAMES or path.suffix not in DOC_CONTRACT_SUFFIXES:
            continue
        parent = path.parent
        while True:
            if not _ignored_repo_path(parent, project_root):
                required.add(parent)
            if parent == project_root:
                break
            parent = parent.parent
    return sorted(required)


def _relative_doc_path(path: Path, project_root: Path) -> str:
    rel = path.relative_to(project_root)
    return path.name if rel == Path(".") else str(rel)


def test_meaningful_project_dirs_have_agents_and_readme(project_root: Path) -> None:
    missing: list[str] = []
    for directory in _repo_doc_contract_dirs(project_root):
        filenames = {"AGENTS.md", "AUTOMATION.md"} if directory == project_root / ".github" else DOC_FILENAMES
        for filename in sorted(filenames):
            doc = directory / filename
            if not doc.is_file():
                rel_dir = directory.relative_to(project_root)
                prefix = "" if rel_dir == Path(".") else f"{rel_dir}/"
                missing.append(f"{prefix}{filename}")

    assert not missing, "missing local documentation contracts: " + ", ".join(missing)


def test_link_checker_import_preserves_source_path() -> None:
    """A duplicate editable source path changes the distributions bound by negative controls."""
    original = sys.path.copy()
    try:
        from scripts import check_docs_links

        assert sys.path == original
        importlib.reload(check_docs_links)
        assert sys.path == original
    finally:
        sys.path[:] = original


def test_public_links_require_tracked_destinations(tmp_path: Path, project_root: Path) -> None:
    from scripts.check_docs_links import broken_links

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    source = tmp_path / "docs/reference/links.md"
    source.parent.mkdir(parents=True)
    generator = tmp_path / "scripts/generate_figures.py"
    generator.parent.mkdir()
    generator.write_bytes((project_root / "scripts/generate_figures.py").read_bytes())
    source.write_text("[Scripts](../../scripts/)\n[Build]: <../../scripts/generate_figures.py?raw#main>\n", encoding="utf-8")
    subprocess.run(["git", "add", "--", "docs", "scripts"], cwd=tmp_path, check=True)
    assert broken_links(tmp_path, [source]) == []

    subprocess.run(["git", "rm", "--cached", "-q", "--", "scripts/generate_figures.py"], cwd=tmp_path, check=True)
    assert generator.is_file()
    assert broken_links(tmp_path, [source]) == [
        "docs/reference/links.md:1 -> ../../scripts/",
        "docs/reference/links.md:2 -> ../../scripts/generate_figures.py?raw#main",
    ]


def test_linked_badge_checks_both_destinations(tmp_path: Path) -> None:
    from gates.documentation_links import broken_links

    page = tmp_path / "README.md"
    page.write_text("[![DOI](badge.svg)](record.md)\n", encoding="utf-8")
    badge = tmp_path / "badge.svg"
    badge.write_text("<svg/>", encoding="utf-8")
    assert broken_links(tmp_path, [page]) == ["README.md:1 -> record.md"]
    (tmp_path / "record.md").write_text("# Record\n", encoding="utf-8")
    assert broken_links(tmp_path, [page]) == []
    badge.unlink()
    assert broken_links(tmp_path, [page]) == ["README.md:1 -> badge.svg"]


def test_tracked_alias_needs_a_published_target(tmp_path: Path) -> None:
    from gates.documentation_links import broken_links

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    page = tmp_path / "README.md"
    page.write_text("[Guide](guide.txt)\n", encoding="utf-8")
    target = tmp_path / "manual.txt"
    target.write_text("Guide\n", encoding="utf-8")
    alias = tmp_path / "guide.txt"
    alias.symlink_to(target.name)
    subprocess.run(["git", "add", "--", "README.md", "guide.txt", "manual.txt"], cwd=tmp_path, check=True)
    assert broken_links(tmp_path, [page]) == []

    generated = tmp_path / "output/report.txt"
    generated.parent.mkdir()
    generated.write_text("Generated report\n", encoding="utf-8")
    alias.unlink()
    alias.symlink_to(generated.relative_to(tmp_path))
    subprocess.run(["git", "add", "--", "guide.txt"], cwd=tmp_path, check=True)
    assert broken_links(tmp_path, [page]) == ["README.md:1 -> guide.txt"]


@pytest.mark.parametrize("git_backed", [True, False])
def test_public_links_reject_build_only_paths_even_in_a_built_copy(tmp_path: Path, git_backed: bool) -> None:
    from scripts.check_docs_links import broken_links

    source = tmp_path / "docs/reference/links.md"
    source.parent.mkdir(parents=True)
    source.write_text(
        "[Generated directory](../../output/)\n"
        "![Generated file](../../output/figures/opd_reader_map.png)\n"
        "[Checked directory](../../output-backup/)\n",
        encoding="utf-8",
    )
    if git_backed:
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
        subprocess.run(["git", "add", "--", "docs"], cwd=tmp_path, check=True)
    expected = [
        "docs/reference/links.md:1 -> ../../output/",
        "docs/reference/links.md:2 -> ../../output/figures/opd_reader_map.png",
        "docs/reference/links.md:3 -> ../../output-backup/",
    ]
    assert broken_links(tmp_path, [source]) == expected
    image = tmp_path / "output/figures/opd_reader_map.png"
    image.parent.mkdir(parents=True)
    image.touch()
    assert broken_links(tmp_path, [source]) == expected


def test_standalone_copy_excludes_local_environment_files(tmp_path: Path) -> None:
    from gates.documentation_links import broken_links

    local = ["src/example.egg-info/PKG-INFO", ".venv-dev/pyvenv.cfg", "lean/lake-packages/demo/README.md"]
    for name in local:
        target = tmp_path / name
        target.parent.mkdir(parents=True)
        target.touch()
    page = tmp_path / "README.md"
    page.write_text("".join(f"[Local]({name})\n" for name in local), encoding="utf-8")
    assert broken_links(tmp_path, [page]) == [f"README.md:{i} -> {name}" for i, name in enumerate(local, 1)]


def test_staged_figure_requires_the_authored_link_and_its_target(project_root: Path, tmp_path: Path) -> None:
    from PIL import Image

    from gates.documentation_links import broken_links, check_staged_page, expected_figures
    from manuscript.hydrate import write_resolved_manuscript
    from visualizations.figure_registry import render_section_figures

    name = "02_intro_motivation.md"
    source = tmp_path / "docs/manuscript" / name
    source.parent.mkdir(parents=True)
    figure = render_section_figures(project_root, "intro_motivation")
    source.write_text(figure, encoding="utf-8")
    page = write_resolved_manuscript(tmp_path, {}) / name
    expected = expected_figures(project_root)[name]
    chapters = {name: expected}
    assert broken_links(tmp_path, [source], chapters=chapters) == []
    invalid = ["Missing figure.\n", f"```md\n{figure}\n```\n", f"<!--\n{figure}\n-->\n"]
    for text in invalid:
        source.write_text(text, encoding="utf-8")
        assert broken_links(tmp_path, [source], chapters=chapters) == [
            f"docs/manuscript/{name}: figure links differ from section bindings"
        ]
    source.write_text(figure, encoding="utf-8")
    target = tmp_path / "output/figures/opd_reader_map.png"
    target.parent.mkdir()
    Image.new("RGB", (2, 2)).save(target)
    check_staged_page(page, expected)

    saved = target.read_bytes()
    target.write_bytes(b"not a PNG")
    with pytest.raises(ValueError, match="opd_reader_map.png"):
        check_staged_page(page, expected)
    target.unlink()
    with pytest.raises(ValueError, match="opd_reader_map.png"):
        check_staged_page(page, expected)
    target.write_bytes(saved)
    check_staged_page(page, expected)
    for text in invalid:
        page.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match=name):
            check_staged_page(page, expected)
    page.unlink()
    with pytest.raises(ValueError, match=name):
        check_staged_page(page, expected)


def test_required_figure_reuse_cannot_be_replaced_by_prose(project_root: Path, tmp_path: Path) -> None:
    from gates.documentation_links import broken_links, expected_figures

    name = "12_results_si_tmaze.md"
    page = tmp_path / "docs/manuscript" / name
    page.parent.mkdir(parents=True)
    original = (project_root / "docs/manuscript" / name).read_text(encoding="utf-8")
    page.write_text(original, encoding="utf-8")
    chapters = {name: expected_figures(project_root)[name]}
    assert broken_links(tmp_path, [page], chapters=chapters) == []
    reuse = next(line for line in original.splitlines() if line.startswith("*See [@fig:"))
    linked = reuse.replace("] (", "] ([audit](audit.md) ", 1)
    page.write_text(original.replace(reuse, linked), encoding="utf-8")
    audit = page.with_name("audit.md")
    audit.write_text("# Audit\n", encoding="utf-8")
    assert broken_links(tmp_path, [page], chapters=chapters) == []
    audit.unlink()
    number = original.splitlines().index(reuse) + 1
    assert broken_links(tmp_path, [page], chapters=chapters) == [f"docs/manuscript/{name}:{number} -> audit.md"]

    page.write_text(original.replace(reuse, "See [@fig:si_tmaze_model_matrices]."), encoding="utf-8")
    assert broken_links(tmp_path, [page], chapters=chapters) == [
        f"docs/manuscript/{name}: figure links differ from section bindings"
    ]


def test_saved_edition_cannot_borrow_another_output_tree(tmp_path: Path) -> None:
    from gates.documentation_links import check_staged_figures

    other = tmp_path / "other"
    other.mkdir()
    (tmp_path / "output").symlink_to(other, target_is_directory=True)
    with pytest.raises(ValueError, match="aliased manuscript stage"):
        check_staged_figures(tmp_path)


def test_flat_documentation_index_is_complete(project_root: Path) -> None:
    docs = project_root / "docs"
    index = docs / "documentation-index.md"
    assert "(documentation-index.md)" in (docs / "README.md").read_text(encoding="utf-8")
    linked = re.findall(r"\]\(([^)]+\.md)\)", index.read_text(encoding="utf-8"))
    expected = {path.relative_to(docs).as_posix() for path in docs.rglob("*.md")}
    assert len(linked) == len(set(linked)), "duplicate documentation index entries"
    assert set(linked) == expected, (
        f"documentation index missing {sorted(expected - set(linked))}; unexpected {sorted(set(linked) - expected)}"
    )


def test_lean_docs_and_config_use_current_module_name(project_root: Path) -> None:
    surfaces = [
        project_root / "AGENTS.md",
        project_root / "tracks.yaml",
        project_root / "lean" / "README.md",
        project_root / "lean" / "OnPolicyDistillation" / "README.md",
        project_root / "lean" / "lake-manifest.json",
    ]
    for path in surfaces:
        text = path.read_text(encoding="utf-8")
        assert "TemplateActiveInference" not in text, _relative_doc_path(path, project_root)
        assert "OnPolicyDistillation" in text, _relative_doc_path(path, project_root)


def test_source_docs_include_firstprinciples_package(project_root: Path) -> None:
    for path in (project_root / "src" / "README.md", project_root / "src" / "AGENTS.md"):
        text = path.read_text(encoding="utf-8")
        assert "firstprinciples/" in text


def test_imrad_docs_use_local_validation_contracts(project_root: Path) -> None:
    for path in (project_root / "docs" / "manuscript" / "sections" / "imrad").rglob("*"):
        if path.name not in DOC_FILENAMES:
            continue
        text = path.read_text(encoding="utf-8")
        assert "infrastructure.validation.evidence_registry" not in text
        assert "manuscript injection / rendering pipeline" not in text


def test_rendering_reproducibility_reference_is_signposted(project_root: Path) -> None:
    docs_readme = (project_root / "docs" / "README.md").read_text(encoding="utf-8")
    project_readme = (project_root / "README.md").read_text(encoding="utf-8")
    reference = project_root / "docs" / "reference" / "rendering-reproducibility.md"

    assert "rendering-reproducibility.md" in docs_readme
    assert "rendering-reproducibility.md" in project_readme
    assert reference.is_file()

    text = reference.read_text(encoding="utf-8")
    for phrase in (
        "single hydration boundary",
        "Generated artifacts",
        "Authored surfaces",
        "Root output parity",
        "Figure rendering contract",
    ):
        assert phrase in text


def test_readiness_docs_signpost_canonical_chain_and_soak_validator(project_root: Path) -> None:
    project_readme = (project_root / "README.md").read_text(encoding="utf-8")
    config_guide = (project_root / "docs" / "reference" / "configuration-and-extension.md").read_text(encoding="utf-8")

    assert "scripts/run_full_chain.py --render" in project_readme
    assert "docs/manuscript/config.yaml" in project_readme
    assert "run_test_isolation_soak.py --validate-report" in config_guide
    assert "--require-complete" in config_guide
    assert "scripts/audit_roadmap_tasks.py" in config_guide
    assert "`tasks.yaml`" in config_guide
    assert "taskboard surface" in config_guide


def test_public_docs_list_every_registered_current_figure(project_root: Path) -> None:
    registry = load_figure_registry(project_root)
    surfaces = {
        "README.md": (project_root / "README.md").read_text(encoding="utf-8"),
        "AGENTS.md": (project_root / "AGENTS.md").read_text(encoding="utf-8"),
        "docs/manuscript/SYNTAX.md": (project_root / "docs" / "manuscript" / "SYNTAX.md").read_text(encoding="utf-8"),
    }
    for surface, text in surfaces.items():
        for figure_id in registry:
            assert figure_id in text, f"{surface} does not mention registered figure {figure_id}"


def test_figure_docs_signpost_cover_scope_and_accessibility_audit(project_root: Path) -> None:
    figure_docs = (project_root / "docs" / "manuscript" / "guides" / "figures.md").read_text(encoding="utf-8")
    viz_readme = (project_root / "src" / "visualizations" / "README.md").read_text(encoding="utf-8")
    root_readme = (project_root / "README.md").read_text(encoding="utf-8")
    combined = "\n".join([figure_docs, viz_readme, root_readme])

    for phrase in (
        "finite-model active-inference reading/correspondence",
        "OPD = Active Inference",
        "palette_contrast_report",
        "font_role_report",
        "cover wording",
        "cover quantitative-free status",
        "quantitative-free overview schematic",
        "body figures and tables",
        "font-role floors",
        "caption-claim contract",
        "display_transform",
        "caption_claims_ok",
        "all_caption_claims_ok",
    ):
        assert phrase in combined


def test_public_docs_pin_canonical_si_artifacts_without_legacy_modes(project_root: Path) -> None:
    surfaces = [
        (project_root / "README.md").read_text(encoding="utf-8"),
        (project_root / "AGENTS.md").read_text(encoding="utf-8"),
        (project_root / "docs" / "AGENTS.md").read_text(encoding="utf-8"),
    ]
    combined = "\n".join(surfaces)
    for phrase in (
        "full_tmaze_sophisticated_inference",
        "sophisticated_inference",
        "si_tmaze_summary.json",
        "si_tmaze_model_matrices.json",
        "pymdp_policy_posterior_grid.json",
        "pymdp_runtime_diagnostics.json",
        "vanilla planning is comparison-only",
    ):
        assert phrase in combined
    for stale in ("--mode", "state_inference", "policy_inference", "pymdp_mode"):
        assert stale not in combined


def test_public_docs_use_working_lifecycle_paths(project_root: Path) -> None:
    """Reader-facing docs must not drift back to template or active lifecycle paths."""
    surfaces = [
        project_root / "README.md",
        project_root / "STANDALONE.md",
        project_root / "AGENTS.md",
        project_root / "docs" / "README.md",
        project_root / "docs" / "AGENTS.md",
        project_root / "docs" / "reference" / "README.md",
        project_root / "docs" / "reference" / "AGENTS.md",
        project_root / "docs" / "reference" / "rendering-reproducibility.md",
        project_root / "docs" / "manuscript" / "sheaf" / "README.md",
        project_root / "tests" / "AGENTS.md",
        project_root / "src" / "validation_spine" / "AGENTS.md",
    ]
    forbidden = (
        "projects/active/active_inference_on_policy_distillation",
        "active/active_inference_on_policy_distillation",
        "projects/templates/template_active_inference",
        "template_active_inference",
        "output/templates/active_inference_on_policy_distillation",
        "--project active_inference_on_policy_distillation",
    )
    for path in surfaces:
        text = path.read_text(encoding="utf-8")
        for stale in forbidden:
            assert stale not in text, f"{path.relative_to(project_root)} contains stale path {stale}"

    assert "working/active_inference_on_policy_distillation" in (project_root / "README.md").read_text(encoding="utf-8")
