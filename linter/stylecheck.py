#!/usr/bin/env python3
"""Run the style checker: `linter/stylecheck.py [paths] [options]`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from stylecheck.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
