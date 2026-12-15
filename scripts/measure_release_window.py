#!/usr/bin/env python3
"""Summarize retained Ubuntu release attempts without contacting GitHub."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.gate import CI_ARM_ORDER, CONFORMANCE_WORKFLOW, PROJECT_ROOT, SRC

sys.path.insert(0, str(SRC))
from orchestration.release_window import report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--check", action="store_true", help="exit 1 if the measurement is incomplete")
    args = parser.parse_args()
    try:
        result = report(args.directory, PROJECT_ROOT / CONFORMANCE_WORKFLOW, CI_ARM_ORDER)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.error(f"invalid attempt inventory: {error}")
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(args.check and not result["measured"])


if __name__ == "__main__":
    sys.exit(main())
