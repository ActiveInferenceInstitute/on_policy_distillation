"""Check public Markdown paths and the separately staged manuscript figures."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

# In a standalone copy without a Git index, exclude build products explicitly.
_IGNORED = {".git", ".lake", ".mypy_cache", ".pytest_cache", ".ruff_cache", "__pycache__", "htmlcov", "output"}
# Look ahead so the destination inside a linked badge is visited too.
_INLINE = re.compile(r'(?=\[(?:[^\[\]]|\[[^\[\]]*\])*\]\(\s*(<[^>]*>|[^)\s]+)(?:\s+"[^"]*")?\s*\))')
_DEFINITION = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(<[^>]*>|\S+)")
_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
# WHY: a hydrated caption can contain square brackets (matrix dimensions).
# The closing ]( and the adjacent Pandoc identifier delimit the binding.
_FIGURE = re.compile(
    r"^!\[(?:(?!\]\().)*\]\(([^)\s]+)\)\{#(fig:[\w-]+)(?=\s|\})"
    r"|^\*See \[@(fig:[\w-]+)\] \(.+\)\*$",
    re.MULTILINE,
)
_TEX_FIGURE = re.compile(
    r"\\includegraphics(?:\[(?:(?!\\includegraphics).)*?\])?\{([^{}]+)\}"
    r"|\\emph\{See\s+(?:\{\[\}|\[)@(fig:[\w\\-]+)",
    re.DOTALL,
)
# A reused figure has a label but no second image destination.
FigureLinks = list[tuple[str | None, str]]


def _prose_lines(text: str) -> Iterator[tuple[int, str]]:
    """Keep original line numbers and ignore examples until their matching closing fence."""
    fence = ""
    for number, line in enumerate(text.splitlines(), start=1):
        marker = _FENCE.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not line[marker.end():].strip():
                fence = ""
        elif marker:
            fence = marker[1]
        else:
            yield number, line


def _figure_links(text: str) -> FigureLinks:
    """Read labeled image destinations outside code examples and manuscript comments."""
    prose = "\n".join(line for _, line in _prose_lines(text))
    matches = _FIGURE.findall(re.sub(r"<!--.*?-->", "", prose, flags=re.DOTALL))
    return [(href or None, label or reuse) for href, label, reuse in matches]


def expected_figures(root: Path) -> dict[str, FigureLinks]:
    """Derive each chapter's ordered image paths and labels independently of the staged files."""
    from manuscript.sheaf import default_manifest_path, load_manifest
    from visualizations.figure_registry import load_figure_registry, load_section_figures

    manifest = load_manifest(default_manifest_path(root))
    pages = {section.id: section.output_name for section in manifest.sections if section.should_compose()}
    pages["coverage_page"] = "00_00_sheaf_coverage.md"
    registry = load_figure_registry(root)
    refs = load_section_figures(root)
    if unknown := refs.keys() - pages.keys():
        raise ValueError(f"unbound figure sections: {sorted(unknown)}")
    expected: dict[str, FigureLinks] = {name: [] for name in ("00_abstract.md", "17_conclusion.md", "99_references.md")}
    for section, name in pages.items():
        expected[name] = [
            (f"../../output/figures/{registry[ref.figure_id].filename}" if ref.labeled else None, f"fig:{ref.figure_id}")
            for ref in refs.get(section, ())
        ]
    labels = {label for links in expected.values() for href, label in links if href}
    if not labels or any(label not in labels for links in expected.values() for _, label in links):
        raise ValueError("missing manuscript figure declaration")
    return expected


def check_staged_page(page: Path, expected: FigureLinks) -> None:
    """Require the authored image links and their real targets relative to this hydrated page."""
    from manuscript.hydrate import collect_manuscript_tokens

    if not page.is_file() or page.is_symlink() or not page.stat().st_size:
        raise ValueError(f"missing hydrated page: {page.name}")
    text = page.read_text(encoding="utf-8")
    if collect_manuscript_tokens(text):
        raise ValueError(f"unresolved tokens in {page.name}")
    actual = _figure_links(text)
    if actual != expected:
        raise ValueError(f"{page.name}: expected {expected}, found {actual}")
    figures = page.parent.parent.resolve() / "figures"
    for href, _ in actual:
        if href is None:
            continue
        target = page.parent / href
        if target.resolve().parent != figures or target.is_symlink() or not target.is_file():
            raise ValueError(f"{page.name}: invalid staged image {href}")
        with target.open("rb") as image:
            if image.read(8) != b"\x89PNG\r\n\x1a\n":
                raise ValueError(f"{page.name}: invalid PNG signature for {href}")


def check_section_hashes(root: Path, chapters: dict[str, FigureLinks], report: dict) -> None:
    """Bind the saved edition to the exact source and hydrated paths in its native report."""
    rows = {row["section"]: row for row in report["sections"]}
    if report.get("all_fresh") is not True or not (len(rows) == len(report["sections"]) == report["section_count"]):
        raise ValueError("stale or incomplete manuscript staleness report")
    if set(rows) != {f"docs/manuscript/{name}" for name in chapters}:
        raise ValueError("manuscript staleness report has different sections")
    for name in chapters:
        source = f"docs/manuscript/{name}"
        resolved = f"output/manuscript/{name}"
        row = rows[source]
        digest = hashlib.sha256((root / resolved).read_bytes()).hexdigest()
        if not (
            row["resolved_path"] == resolved
            and row["source_sha256"] == hashlib.sha256((root / source).read_bytes()).hexdigest()
            and row["expected_sha256"] == row["resolved_sha256"] == digest
            and row["canonical_hydration_matches"] is True
        ):
            raise ValueError(f"stale manuscript section: {name}")


def check_staged_figures(root: Path) -> None:
    """Check the hydrated edition and authenticate its linked bytes with the native figure records."""
    from roadmap_tracks.integration_audit_artifacts import figure_hash_row_current

    output = root.resolve() / "output"
    for path in (
        output, output / "manuscript", output / "figures", output / "reports", output / "pdf",
        output / "reports/manuscript_staleness_report.json", output / "reports/figure_hash_manifest.json",
        output / "figures/figure_registry.json", output / "pdf/_combined_manuscript.md",
        output / "pdf/_combined_manuscript.tex",
    ):
        if path.is_symlink():
            raise ValueError(f"aliased manuscript stage: {path}")
    expected = expected_figures(root)
    for name, links in expected.items():
        source = root / "docs/manuscript" / name
        if _figure_links(source.read_text(encoding="utf-8")) != links:
            raise ValueError(f"{name}: source links differ from section bindings")
        check_staged_page(output / "manuscript" / name, links)

    report = json.loads((output / "reports/manuscript_staleness_report.json").read_bytes())
    check_section_hashes(root, expected, report)
    registry = json.loads((output / "figures/figure_registry.json").read_bytes())
    manifest = json.loads((output / "reports/figure_hash_manifest.json").read_bytes())
    rows = {row["path"]: row for row in manifest["rows"]}
    if len(rows) != len(manifest["rows"]):
        raise ValueError("duplicate figure hash records")
    for links in expected.values():
        for href, label in links:
            if href is None:
                continue
            name = Path(href).name
            row = rows.get(f"output/figures/{name}", {})
            spec = registry.get(label, {})
            if spec.get("label") != label or spec.get("filename") != name or not figure_hash_row_current(root, row):
                raise ValueError(f"{label}: invalid staged figure evidence for {name}")


def check_combined_figures(root: Path, tex: str) -> None:
    """Require the hydrated chapters and their images in the order consumed by Pandoc."""
    chapters = expected_figures(root)
    # The native combiner places the coverage page after the numbered body.
    order = sorted(chapters, key=lambda name: ("sheaf_coverage" in name, name))
    expected = [pair for name in order for pair in chapters[name]]
    combined = root / "output/pdf/_combined_manuscript.md"
    text = combined.read_text(encoding="utf-8")
    pages = root / "output/manuscript"
    if text != "\n\n".join((pages / name).read_text(encoding="utf-8") for name in order):
        raise ValueError(f"{combined.name} differs from the hydrated chapters")
    if _figure_links(text) != expected:
        raise ValueError(f"figure links differ in {combined.name}")
    standalone = re.sub(r"(?<!\\)%.*", "", tex)
    boundaries = list(re.finditer(r"\\(begin|end)\{document\}", standalone))
    if [marker[1] for marker in boundaries] != ["begin", "end"]:
        raise ValueError("expected one standalone document in emitted TeX")
    live = standalone[boundaries[0].end():boundaries[1].start()]
    commands = _TEX_FIGURE.findall(live)
    if [path or reuse.replace(r"\_", "_") for path, reuse in commands] != [href or label for href, label in expected]:
        raise ValueError("figure links differ in emitted TeX")
    images = [(path, label) for path, label in expected if path]
    labels = re.findall(r"\\label\{(fig:[^{}]+)\}", live)
    blocks = re.findall(r"\\begin\{figure\}(.*?)\\end\{figure\}", live, re.DOTALL)
    if len(blocks) != len(images) or labels != [label for _, label in images] or len(set(labels)) != len(labels):
        raise ValueError("missing or duplicate figure labels in emitted TeX")
    for block, (path, label) in zip(blocks, images, strict=True):
        if _TEX_FIGURE.findall(block) != [(path, "")] or rf"\label{{{label}}}" not in block:
            raise ValueError(f"{label}: mismatched figure block in emitted TeX")


def tracked_files(project_root: Path) -> set[Path]:
    """Read exact path spellings from Git, walking only standalone copies without an index."""
    try:
        result = subprocess.run(
            ["git", "-C", str(project_root), "ls-files", "-z"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        if (project_root / ".git").exists():
            raise
        files: set[Path] = set()
        for directory, children, names in os.walk(project_root):
            folder = Path(directory).relative_to(project_root)
            children[:] = [
                name for name in children
                if name not in _IGNORED and not name.startswith((".venv", ".coverage")) and not name.endswith(".egg-info")
                and not (folder == Path("lean") and name in {"build", "lake-packages"})
            ]
            files.update(folder / name for name in names if name != ".DS_Store" and not name.startswith(".coverage"))
        return files
    return {Path(os.fsdecode(name)) for name in result.stdout.split(b"\0") if name}


def iter_link_targets(text: str) -> list[tuple[int, str]]:
    """Collect inline links, images and reference definitions outside fenced examples."""
    targets: list[tuple[int, str]] = []
    for number, line in _prose_lines(text):
        for match in _INLINE.finditer(line):
            targets.append((number, match.group(1)))
        definition = _DEFINITION.match(line)
        if definition:
            targets.append((number, definition.group(1)))
    return targets


def _in_tree(root: Path, name: Path, entries: set[Path]) -> bool:
    """Require the exact link spelling and its resolved target in the published tree."""
    destination = (root / name).resolve()
    return name in entries and destination.is_relative_to(root) and destination.relative_to(root) in entries


def broken_links(
    project_root: Path,
    files: list[Path],
    *,
    tracked: set[Path] | None = None,
    chapters: dict[str, FigureLinks] | None = None,
) -> list[str]:
    """Require public relative destinations to exist in both the source tree and checkout."""
    if tracked is None:
        tracked = tracked_files(project_root)
    root = project_root.resolve()
    directories = {parent for path in tracked for parent in path.parents}
    broken: list[str] = []
    manuscript = project_root / "docs/manuscript"
    chapters = chapters or {}
    for name in chapters:
        if Path("docs/manuscript") / name not in tracked:
            broken.append(f"missing manuscript source: {name}")
    for source in files:
        relative = source.relative_to(project_root)
        if not source.is_file() or not _in_tree(root, relative, tracked):
            broken.append(f"missing source: {relative}")
            continue
        text = source.read_text(encoding="utf-8")
        if source.parent == manuscript and source.name in chapters:
            if _figure_links(text) != chapters[source.name]:
                broken.append(f"{relative}: figure links differ from section bindings")
            # Repeated references can also contain ordinary public links.
            text = _FIGURE.sub(lambda match: "" if match[1] else match[0], text)
        for number, raw in iter_link_targets(text):
            target = raw.strip("<>")
            if target.startswith(("/", "~")) or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target):
                continue
            path = unquote(target.split("#", 1)[0].split("?", 1)[0])
            if not path:
                continue
            name = Path(os.path.normpath(relative.parent / path))
            dest = project_root / name
            valid = (dest.is_file() and _in_tree(root, name, tracked)) or (
                dest.is_dir() and _in_tree(root, name, directories)
            )
            if not valid:
                broken.append(f"{relative}:{number} -> {target}")
    return broken
