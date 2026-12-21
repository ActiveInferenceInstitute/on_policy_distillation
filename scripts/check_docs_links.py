#!/usr/bin/env python3
"""Check public Markdown against Git, or inspect an existing manuscript stage."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from gates.documentation_links import (
    broken_links,
    check_combined_figures,
    check_staged_figures,
    expected_figures,
    tracked_files,
)


def main() -> int:
    """Run the source check by default, with an explicit read-only check for a built edition."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true", help="check hydrated chapters, figures and combined TeX")
    args = parser.parse_args()
    try:
        if args.staged:
            check_staged_figures(PROJECT_ROOT)
            tex = (PROJECT_ROOT / "output/pdf/_combined_manuscript.tex").read_text(encoding="utf-8")
            check_combined_figures(PROJECT_ROOT, tex)
            print("checked staged manuscript figures and combined Markdown and TeX")
            return 0

        tracked = tracked_files(PROJECT_ROOT)
        files = sorted(PROJECT_ROOT / path for path in tracked if path.suffix.lower() == ".md")
        broken = broken_links(PROJECT_ROOT, files, tracked=tracked, chapters=expected_figures(PROJECT_ROOT))
    except (OSError, ValueError, KeyError) as exc:
        print(f"link check failed: {exc}", file=sys.stderr)
        return 1
    for row in broken:
        print(f"broken link: {row}")
    print(f"checked {len(files)} markdown files; {len(broken)} broken relative link(s)")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
