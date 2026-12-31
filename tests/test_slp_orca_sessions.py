from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "bin" / "slp-orca-sessions"


class SessionTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="slp-sessions-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        loader = importlib.machinery.SourceFileLoader("slp_orca_sessions", str(SCRIPT))
        self.mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(self.mod)
        self.mod.PASEO_AGENTS = self.root / "agents"
        self.mod.CLAUDE_PROJECTS = self.root / "projects"
        self.mod.OPENCODE_DB = self.root / "none.db"
        (self.root / "projects" / "p").mkdir(parents=True)
        (self.root / "agents" / "a").mkdir(parents=True)

    def agent(self, sid: str, provider: str = "claude", cwd: str | None = None, transcript: bool = True) -> None:
        if transcript:
            (self.root / "projects" / "p" / f"{sid}.jsonl").write_text("{}")
        (self.root / "agents" / "a" / f"{sid}.json").write_text(json.dumps(
            {"provider": provider, "cwd": cwd or str(self.root), "updatedAt": "2026-12-01T00:00:00Z", "title": sid,
             "persistence": {"sessionId": sid}}))  # fmt: skip

    def test_only_openable_sessions_are_listed(self) -> None:
        self.agent("ok")
        self.agent("expired", transcript=False)
        self.agent("no-folder", cwd="/nonexistent/x")
        self.agent("peer", provider="slp-claude-checker")
        self.assertEqual([s["id"] for s in self.mod.sessions()], ["ok"])
        self.assertEqual({s["id"] for s in self.mod.sessions(True)}, {"ok", "peer"})

    def test_claude_session_opens_as_a_fork_and_registers_the_folder(self) -> None:
        calls: list[tuple[str, ...]] = []

        def fake(*args: str) -> dict:
            calls.append(args)
            if args[0] == "terminal":
                return {"ok": True, "result": {"terminal": {"handle": "t1"}}}
            return {"ok": args[0] == "repo"}

        self.mod.orca = fake
        self.agent("ok")
        self.assertEqual(self.mod.open_session(self.mod.sessions()[0]), "t1")
        self.assertEqual(calls[1][-1], "folder")
        self.assertIn("claude --resume ok --fork-session", calls[2])


if __name__ == "__main__":
    unittest.main()
