"""Typography contract for the dense PDF build.

These guard the config-driven typography invariants against silent re-breakage
by the repo's convergent automation (which re-authors files toward green). They
are source-level contracts — cheap, no render, no mocks — pinning exactly the
failure modes observed while wiring smaller font + tiny margins + red links:

* the preamble must be a fenced ```latex block (an unfenced preamble is recovered
  only by a whitelist fallback and should not be relied on here);
* the font scaling must use ``\\changefontsize[<baselineskip>]{<size>}`` — the
  baselineskip is the OPTIONAL bracketed arg. The double-brace form
  ``\\changefontsize{9pt}{11pt}`` silently prints the second brace as body text
  (a stray "11pt" leaked onto page 1 before this was caught);
* margins are config-driven (``config.yaml`` ``metadata.geometry``) and must be
  declared in exactly one place — the preamble must NOT also load ``\\geometry``
  or the two declarations clash.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PREAMBLE = PROJECT_ROOT / "docs" / "manuscript" / "preamble.md"
CONFIG = PROJECT_ROOT / "docs" / "manuscript" / "config.yaml"


def _fenced_latex(preamble_text: str) -> str:
    blocks = re.findall(r"```\s*latex\s*\n(.*?)\n\s*```", preamble_text, re.DOTALL)
    return "\n".join(blocks)


@pytest.mark.render_slow
@pytest.mark.artifact_slow
@pytest.mark.mutates_artifacts
def test_declared_typography_reaches_emitted_tex() -> None:
    """Consumed-inventory gate: every declared typography knob reaches the render.

    Declaring a knob is not enough — it must be *consumed* into the emitted LaTeX
    (a knob can be named yet overridden/dropped and change no pixel). Binds the
    silent declared-vs-rendered gap: config geometry and the preamble font-scale must
    both appear verbatim in the rendered .tex. Renders the combined `.tex` on demand
    (pandoc → LaTeX, no PDF compile) using the same preamble include and geometry
    variable as the canonical PDF render, so the gate always runs instead of skipping.
    """
    from gates.documentation_links import check_combined_figures, expected_figures
    from manuscript.pdf_render import render_combined_tex

    tex = render_combined_tex(PROJECT_ROOT).read_text(encoding="utf-8")
    check_combined_figures(PROJECT_ROOT, tex)
    for command in (r"\includegraphics", r"\emph{See "):
        with pytest.raises(ValueError, match="emitted TeX"):
            check_combined_figures(PROJECT_ROOT, tex.replace(command, "%" + command, 1))
    end = r"\end{document}"
    before, start, last = tex.replace(end, "", 1).rpartition(r"\begin{figure}")
    with pytest.raises(ValueError, match="emitted TeX"):
        check_combined_figures(PROJECT_ROOT, before + end + start + last)
    for links in expected_figures(PROJECT_ROOT).values():
        for href, label in links:
            if href is None:
                target = rf"\label{{{label}}}"
                for replacement in ("", target + target):
                    with pytest.raises(ValueError, match="emitted TeX"):
                        check_combined_figures(PROJECT_ROOT, tex.replace(target, replacement, 1))
    config = yaml.safe_load(CONFIG.read_text())
    geometry = (config.get("metadata") or {}).get("geometry", "")
    assert geometry and geometry in tex, f"declared geometry {geometry!r} did not reach the emitted tex"
    latex = _fenced_latex(PREAMBLE.read_text())
    fontsize_decl = re.search(r"\\changefontsize\[[^\]]+\]\{[^}]+\}", latex)
    assert fontsize_decl, "no bracketed changefontsize in preamble"
    assert fontsize_decl.group(0) in tex, "declared font scaling did not reach the emitted tex"


def test_preamble_is_fenced() -> None:
    """The preamble ships a ```latex fence (not raw, drop-prone LaTeX)."""
    assert _fenced_latex(PREAMBLE.read_text()), "preamble.md must contain a ```latex fenced block"


def test_changefontsize_uses_bracketed_baselineskip() -> None:
    """Font scaling uses the bracketed optional-baselineskip form (no leaked token).

    Pins the exact arg-order bug: the double-brace form prints the second arg as
    body text, so it must never appear.
    """
    latex = _fenced_latex(PREAMBLE.read_text())
    assert "\\changefontsize" in latex, "expected \\changefontsize for dense body font"
    # Correct: \changefontsize[11pt]{9pt}
    assert re.search(r"\\changefontsize\[[^\]]+\]\{[^}]+\}", latex), (
        "\\changefontsize must use the [baselineskip]{size} bracketed form"
    )
    # Incorrect: \changefontsize{..}{..} leaks the second brace as a body token.
    # Allow intervening whitespace so a spaced double-brace cannot slip past.
    assert not re.search(r"\\changefontsize\s*\{[^}]+\}\s*\{[^}]+\}", latex), (
        "double-brace \\changefontsize{..}{..} leaks a stray token onto the page"
    )


def test_margins_are_config_driven_single_source() -> None:
    """Margins live in config metadata.geometry; the preamble must not also set them."""
    config = yaml.safe_load(CONFIG.read_text())
    geometry = (config.get("metadata") or {}).get("geometry")
    assert geometry, "config.yaml metadata.geometry must declare page margins"
    assert "margin" in geometry, f"unexpected geometry value: {geometry!r}"
    assert "bottom=" in geometry, f"bottom margin must be explicitly larger: {geometry!r}"

    latex = _fenced_latex(PREAMBLE.read_text())
    assert "\\geometry" not in latex, "preamble must NOT declare \\geometry (config owns margins)"
    assert "{geometry}" not in latex, "preamble must NOT load the geometry package (pandoc loads it)"
