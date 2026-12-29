"""Sandbox entrypoint: copy the bind receipt to the output directory.

The live bot runs outside the sandbox (see src/bot.py); inside the
network-isolated grader this program only publishes PREDICTED.json.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    source = bot_dir / "PREDICTED.json"
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        # Fail loudly on a corrupt receipt instead of publishing it;
        # the bytes themselves are copied unchanged either way.
        json.loads(source.read_bytes().decode("utf-8"))
        shutil.copyfile(source, output_dir / "PREDICTED.json")
    except OSError as exc:
        print(f"PREDICTED.json could not be copied from {bot_dir}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
