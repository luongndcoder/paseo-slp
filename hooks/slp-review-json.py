#!/usr/bin/env python3
"""PostToolUse(Write|Edit) hook of the SLP reviewers: validate a review file as soon as it is written.

An invalid review costs a whole extra round, because the Lead only finds out from slp-evidence. Exit 2 shows the errors
to the reviewer, who still has the diff in context.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

REVIEW = re.compile(r"/\.slp/(slices/[^/]+/review\.\d+|final-review|integration-review)\.json$")


def main() -> int:
    try:
        path = json.load(sys.stdin)["tool_input"]["file_path"]
    except (ValueError, KeyError, TypeError):
        return 0
    if not REVIEW.search(path):
        return 0
    validate = Path(__file__).resolve().parent.parent / "bin" / "slp-validate"
    res = subprocess.run([str(validate), path, "--kind", "review"], capture_output=True, text=True)
    if res.returncode:
        print(f"SLP: this review file is not valid, fix it now:\n{(res.stdout + res.stderr).strip()[:1500]}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
