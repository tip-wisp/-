#!/usr/bin/env python3
"""Single-command entry point for the research-visualization skill.

Thin wrapper so the harness agent has one obvious command next to SKILL.md:

    python run.py --case /input/case.json --out /app/output
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts"))

import plot_case  # noqa: E402

if __name__ == "__main__":
    sys.exit(plot_case.main())
