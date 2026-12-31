#!/usr/bin/env python3
"""PreToolUse(Bash) hook of the SLP bots on Orca: who may be started, and how.

Always: no `worker-start --agent`, which starts a bare agent without role prompt, role settings or shared rules.
`--dispatch a,b`: only these slp-orca profiles may be dispatched (the Supervisor leaves Builders and Checkers to Leads).
It limits nothing else; git and shell stay open (owner decision 2026-11-18). Quoted text (a message that mentions a
command) is not a command. Input it cannot parse is allowed: this catches a slip, not an attack.
"""
from __future__ import annotations

import json
import shlex
import sys


def refusal(command: str, allowed: list[str] | None) -> str | None:
    lex = shlex.shlex(command.replace("\\\n", " ").replace("\n", " ; "), posix=True, punctuation_chars=True)
    lex.whitespace_split, lex.commenters = True, ""
    words: list[str] = []
    for token in [*lex, ";"]:
        if not set(token) <= set(";&|()"):
            words.append(token)
            continue
        if "worker-start" in words and any(w.split("=", 1)[0] == "--agent" for w in words):
            return ("`worker-start --agent` starts a peer without its SLP role. Use `slp-orca dispatch <profile>` "
                    "(`slp-orca profiles` lists them).")
        if allowed is not None and len(words) > 2 and words[0].endswith("slp-orca") and words[1] == "dispatch":
            if not set(allowed) & set(words[2:]):
                return f"this bot dispatches only {', '.join(allowed)}; hand other work to the SLP Lead bot."
        words = []
    return None


def main() -> int:
    allowed = sys.argv[sys.argv.index("--dispatch") + 1].split(",") if "--dispatch" in sys.argv else None
    try:
        reason = refusal(json.load(sys.stdin)["tool_input"]["command"], allowed)
    except (ValueError, KeyError, TypeError, AttributeError):
        return 0
    if reason:
        print(f"SLP: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
