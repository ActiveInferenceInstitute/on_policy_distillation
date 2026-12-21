"""Test the standalone PDF command and receipt independently of a TeX installation.

The typography gate renders real LaTeX with Pandoc. The separate render arm
composes the project and runs Pandoc with XeLaTeX to produce its canonical PDF.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Add project src to path so manuscript.render_helpers resolves stand-alone.
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from manuscript import pdf_render  # noqa: E402
from manuscript.hydrate import write_resolved_manuscript  # noqa: E402
from manuscript.pdf_render import _tex_escape, build_cover_tex  # noqa: E402
from manuscript.render_helpers import extract_preamble, geometry_string  # noqa: E402


def test_extract_preamble_reads_fenced_latex(tmp_path: Path) -> None:
    f = tmp_path / "preamble.md"
    f.write_text("intro\n```latex\n\\changefontsize[11pt]{9pt}\n```\n", encoding="utf-8")
    assert "\\changefontsize[11pt]{9pt}" in extract_preamble(f)


def test_extract_preamble_missing_returns_empty(tmp_path: Path) -> None:
    assert extract_preamble(tmp_path / "nope.md") == ""


def test_geometry_from_config(tmp_path: Path) -> None:
    f = tmp_path / "config.yaml"
    f.write_text("metadata:\n  geometry: margin=0.5in\n", encoding="utf-8")
    assert geometry_string(f) == "margin=0.5in"


def test_geometry_default_when_absent(tmp_path: Path) -> None:
    f = tmp_path / "config.yaml"
    f.write_text("metadata:\n  license: MIT\n", encoding="utf-8")
    assert geometry_string(f) == "margin=0.5in"


def test_render_pdf_imports_no_infrastructure() -> None:
    """The renderer script must not import the monorepo infrastructure."""
    script = (PROJECT_ROOT / "scripts" / "render_pdf.py").read_text(encoding="utf-8")
    module = (PROJECT_ROOT / "src" / "manuscript" / "pdf_render.py").read_text(encoding="utf-8")
    assert "import infrastructure" not in script
    assert "from infrastructure" not in script
    assert "import infrastructure" not in module
    assert "from infrastructure" not in module


def test_cover_image_dimensions_are_config_driven() -> None:
    """The title-page graphical abstract uses config width/max_height, not hard-coded sizing."""
    src = (PROJECT_ROOT / "src" / "manuscript" / "pdf_render.py").read_text(encoding="utf-8")
    assert 'front.get("width")' in src
    assert 'front.get("max_height")' in src
    assert "width={abstract_width},height={abstract_max_height}" in src
    assert "0.52\\textheight" not in src
    config = yaml.safe_load((PROJECT_ROOT / "docs" / "manuscript" / "config.yaml").read_text(encoding="utf-8"))
    front = config["front_matter"]["graphical_abstract"]
    assert front["max_height"] == r"0.58\textheight"


def test_render_pdf_script_is_thin_facade() -> None:
    src = (PROJECT_ROOT / "scripts" / "render_pdf.py").read_text(encoding="utf-8")
    assert "from manuscript.pdf_render import" in src
    assert "def build_cover_tex" not in src
    assert "subprocess.run" not in src

    # Load each real CLI without running main or inheriting another CLI's imports.
    probe = """
import json
import runpy
import sys
from importlib.metadata import distributions
from pathlib import Path

script = Path(sys.argv[1])
src = script.parents[1] / "src"
sys.path[:] = [str(script.parent)] + [p for p in sys.path if Path(p).resolve() != src]
if sys.argv[2] == "editable":
    sys.path.append(str(src))
before = sys.path.copy()
runpy.run_path(str(script))
packages = sorted((dist.metadata["Name"], dist.version) for dist in distributions())
print(json.dumps([before, sys.path, packages]))
"""
    scripts = ("record_negative_controls.py", "validate_outputs.py", "z_generate_manuscript_variables.py", "render_pdf.py")
    for context in ("standalone", "editable"):
        profiles = {}
        for script in scripts:
            output = subprocess.check_output(
                [sys.executable, "-I", "-B", "-c", probe, str(PROJECT_ROOT / "scripts" / script), context],
                cwd=PROJECT_ROOT,
            )
            before, after, packages = json.loads(output)
            assert after == [str(PROJECT_ROOT / "src"), *before], (script, context)
            profiles[script] = packages
        for producer in scripts[:-1]:
            assert profiles["render_pdf.py"] == profiles[producer], (producer, context)


def test_render_helpers_imports_no_infrastructure() -> None:
    """render_helpers.py is self-contained — no monorepo infrastructure import."""
    src = (PROJECT_ROOT / "src" / "manuscript" / "render_helpers.py").read_text(encoding="utf-8")
    assert "import infrastructure" not in src
    assert "from infrastructure" not in src


def test_tex_escape_covers_latex_specials() -> None:
    escaped = _tex_escape("A&B%$#_{}~\\")
    assert escaped == r"A\&B\%\$\#\_\{\}\textasciitilde{}\textbackslash\{\}"


def test_build_cover_tex_uses_metadata_authors_and_graphical_abstract(tmp_path: Path) -> None:
    image = tmp_path / "output" / "figures" / "graphical_abstract.png"
    image.parent.mkdir(parents=True)
    Image.new("RGB", (2, 2)).save(image)
    config = {
        "paper": {
            "title": "A&B Study",
            "subtitle": "Active_Inference",
            "version": "1.2",
            "date": "2026-06-08",
        },
        "authors": [
            {
                "name": "Ada_Lovelace",
                "affiliation": "Lab & Field",
                "email": "ada@example.test",
                "orcid": "0000-0000",
            }
        ],
        "front_matter": {
            "graphical_abstract": {
                "enabled": True,
                "caption": "Caption_with_%_sign",
                "width": r"0.8\textwidth",
                "max_height": r"0.3\textheight",
            }
        },
    }

    tex = build_cover_tex(config, tmp_path)

    assert r"A\&B Study" in tex
    assert r"Active\_Inference" in tex
    assert r"Ada\_Lovelace" in tex
    assert r"Lab \& Field" in tex
    assert r"\texttt{ada@example.test}" in tex
    assert "ORCID:~0000-0000" in tex
    assert f"{{{image}}}" in tex
    assert r"width=0.8\textwidth,height=0.3\textheight" in tex
    assert r"Caption\_with\_\%\_sign" in tex


def test_build_cover_tex_omits_graphical_abstract_when_missing(tmp_path: Path) -> None:
    tex = build_cover_tex({"front_matter": {"graphical_abstract": {"enabled": True}}}, tmp_path)
    assert r"\includegraphics" not in tex


def test_render_pdf_returns_two_when_tools_missing(monkeypatch, tmp_path: Path, capsys) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert pdf_render.render_pdf(tmp_path) == 2
    assert "`pandoc` not found" in capsys.readouterr().err
    assert not (tmp_path / "output").exists()
    assert not (tmp_path / "docs").exists()


@pytest.mark.render_slow
def test_render_pdf_requires_xelatex_with_pandoc(monkeypatch, tmp_path: Path, capsys) -> None:
    """Expose only the real Pandoc already required by the typography gate."""
    pandoc = shutil.which("pandoc")
    assert pandoc is not None
    (tmp_path / "pandoc").symlink_to(Path(pandoc).absolute())
    monkeypatch.setenv("PATH", str(tmp_path))
    assert pdf_render.render_pdf(tmp_path) == 2
    assert "`xelatex` not found" in capsys.readouterr().err
    assert not (tmp_path / "output").exists()
    assert not (tmp_path / "docs").exists()


def _prepare_pdf_project(tmp_path: Path) -> Path:
    manuscript = tmp_path / "docs" / "manuscript"
    manuscript.mkdir(parents=True)
    (manuscript / "config.yaml").write_text(
        "metadata:\n  geometry: margin=0.6in\npaper:\n  title: Test PDF\n", encoding="utf-8"
    )
    (manuscript / "preamble.md").write_text("```latex\n\\usepackage{xcolor}\n```\n", encoding="utf-8")
    (manuscript / "references.bib").write_text("@article{x, title={X}}\n", encoding="utf-8")
    (manuscript / "00_00_sheaf_coverage.md").write_text("coverage", encoding="utf-8")
    (manuscript / "01_main.md").write_text("{{section}}", encoding="utf-8")
    resolved = write_resolved_manuscript(tmp_path, {"section": "main"})
    out_dir = tmp_path / "output" / "pdf"
    out_dir.mkdir()
    return pdf_render._combine_sections(resolved, manuscript, out_dir)


def _image_pdf_command(pdf_out: Path) -> list[str]:
    """Read the image from the command's working directory and convert it with Pillow."""
    return [
        sys.executable,
        "-B",
        "-c",
        "import sys\nfrom PIL import Image\nwith Image.open('figure.png') as image:\n    image.save(sys.argv[1])",
        str(pdf_out),
    ]


@pytest.mark.render_slow
def test_render_pdf_records_receipt_and_builds_pandoc_command(tmp_path: Path) -> None:
    combined = _prepare_pdf_project(tmp_path)
    cmd, pdf_out, tools = pdf_render._prepare_pdf_command(tmp_path, combined, None)
    assert combined.name == "_combined_manuscript.md"
    assert combined.read_text(encoding="utf-8") == "main\n\ncoverage"
    assert (combined.parent / "_standalone_combined.md").read_bytes() == combined.read_bytes()
    assert cmd[:4] == ["pandoc", str(combined), "-o", str(pdf_out)]
    assert "--pdf-engine=xelatex" in cmd
    assert "--filter" not in cmd
    assert tools == ("pandoc", "xelatex")
    assert "geometry:margin=0.6in" in cmd
    assert Path(cmd[cmd.index("-H") + 1]).read_text(encoding="utf-8") == "\\usepackage{xcolor}\n"
    assert "Test PDF" in Path(cmd[cmd.index("--include-before-body") + 1]).read_text(encoding="utf-8")
    cite = cmd.index("--citeproc")
    assert cmd[cite + 1 : cite + 3] == ["--bibliography", str(tmp_path / "docs/manuscript/references.bib")]

    crossref = str(tmp_path / "filter tools" / "pandoc-crossref")
    filtered, target, with_filter = pdf_render._prepare_pdf_command(tmp_path, combined, crossref)
    assert filtered == cmd[:cite] + ["--filter", crossref] + cmd[cite:]
    assert target == pdf_out
    assert with_filter == (*tools, crossref)

    # Record only the interpreter that actually converts the image in this temporary project.
    image = tmp_path / "figure.png"
    Image.new("RGB", (4, 4), "white").save(image)
    convert = _image_pdf_command(pdf_out)
    receipt_path = tmp_path / "docs" / "reproducibility" / "render-receipt.json"
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    with pytest.raises(subprocess.CalledProcessError) as missing_head:
        pdf_render._run_pdf_command(tmp_path, convert, pdf_out, (sys.executable,))
    assert missing_head.value.cmd == ["git", "rev-parse", "HEAD"]
    assert not receipt_path.exists()

    subprocess.run(["git", "add", "docs/manuscript"], cwd=tmp_path, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Receipt Test",
            "-c",
            "user.email=receipt@example.invalid",
            "commit",
            "-qm",
            "receipt source",
        ],
        cwd=tmp_path,
        check=True,
    )
    source_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True, capture_output=True, text=True
    ).stdout.strip()

    with pytest.raises(FileNotFoundError) as exc:
        pdf_render._run_pdf_command(tmp_path, convert, pdf_out, (sys.executable, crossref))
    assert exc.value.filename == crossref
    assert not receipt_path.exists()

    assert pdf_render._run_pdf_command(tmp_path, convert, pdf_out, (sys.executable,)) == 0
    pdf = pdf_out.read_bytes()
    assert pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["pdf_path"] == "output/pdf/on_policy_distillation.pdf"
    assert receipt["size_bytes"] == len(pdf)
    assert receipt["sha256"] == hashlib.sha256(pdf).hexdigest()
    assert receipt["source_commit"] == source_commit
    assert receipt["source_worktree_changes"] == []
    version = subprocess.check_output([sys.executable, "--version"], text=True).strip()
    assert version and receipt["renderer_versions"] == {Path(sys.executable).name: version}

    subprocess.run(["git", "add", str(receipt_path)], cwd=tmp_path, check=True)
    (tmp_path / "docs/manuscript/01_main.md").write_text("edited", encoding="utf-8")
    Image.new("RGB", (4, 4), "black").save(image)
    assert pdf_render._run_pdf_command(tmp_path, convert, pdf_out, (sys.executable,)) == 0
    updated = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert updated["source_worktree_changes"] == [" M docs/manuscript/01_main.md"]
    assert updated["sha256"] == hashlib.sha256(pdf_out.read_bytes()).hexdigest()
    assert updated["sha256"] != receipt["sha256"]


def test_render_pdf_returns_pandoc_failure(tmp_path: Path, capfd) -> None:
    """An actual failed conversion must return its status before writing any receipt."""
    pdf_out = tmp_path / "paper.pdf"
    # The input image is absent, so Pillow fails before producing any output.
    assert pdf_render._run_pdf_command(tmp_path, _image_pdf_command(pdf_out), pdf_out, (sys.executable,)) == 1
    err = capfd.readouterr().err
    assert "FileNotFoundError" in err and "figure.png" in err
    assert "pandoc render failed" in err
    assert not pdf_out.exists()
    assert not (tmp_path / "docs" / "reproducibility" / "render-receipt.json").exists()

    # A missing script exits with 2, distinguishing propagation from a blanket exit 1.
    missing = tmp_path / "missing-converter.py"
    assert pdf_render._run_pdf_command(tmp_path, [sys.executable, str(missing)], pdf_out, (sys.executable,)) == 2
    err = capfd.readouterr().err
    assert missing.name in err and "pandoc render failed" in err
    assert not pdf_out.exists()
    assert not (tmp_path / "docs" / "reproducibility" / "render-receipt.json").exists()
