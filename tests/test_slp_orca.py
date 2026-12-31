from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SLP_ORCA = ROOT / "bin" / "slp-orca"
LAUNCHER = ROOT / "bin" / "slp-orca-agent"

FAKE_ORCA = """#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
verb, mode = sys.argv[2], os.environ.get("FAKE_MODE", "")
if verb == "create":
    out = {"ok": True, "result": {"terminal": {"handle": "term_1"}}}
elif verb == "wait":
    trust = mode == "trust"
    out = {"ok": True, "result": {"wait": {"satisfied": not trust, "blockedReason": "agent-trust-workspace" if trust else None}}}
elif mode == "refuse":
    out = {"ok": False, "error": {"code": "refused"}}
else:
    out = {"ok": True, "result": {"dispatchId": "ctx_1", "taskId": "task_1", "runId": "run_1", "state": "ready"}}
print(json.dumps(out))
"""


class SlpOrcaTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="slp-orca-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.log = self.tmp / "log"
        self.fake = self.tmp / "orca"
        self.fake.write_text(FAKE_ORCA)
        self.fake.chmod(0o755)
        self.spec = self.tmp / "spec.md"
        self.spec.write_text("do it")

    def dispatch(self, *extra: str, mode: str = "", profile: str = "slp-builder-sonnet") -> subprocess.CompletedProcess:
        env = {**os.environ, "ORCA_CLI_COMMAND": str(self.fake), "FAKE_LOG": str(self.log), "FAKE_MODE": mode}
        return subprocess.run(
            [str(SLP_ORCA), "dispatch", profile, "--worktree", str(self.tmp), "--title", "t", "--spec-file",
             str(self.spec), *extra], capture_output=True, text=True, env=env)  # fmt: skip

    def calls(self) -> list[list[str]]:
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_dispatch_binds_task_to_the_harnessed_terminal(self) -> None:
        res = self.dispatch("--item", "4")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["dispatchId"], "ctx_1")
        create, _, start = self.calls()
        self.assertIn("slp-orca-agent slp-builder-sonnet", create[create.index("--command") + 1])
        self.assertEqual(start[start.index("--terminal") + 1], "term_1")
        self.assertEqual(start[start.index("--item") + 1], "4")
        self.assertNotIn("--agent", start)

    def test_untrusted_repo_never_gets_a_task(self) -> None:
        res = self.dispatch(mode="trust")
        self.assertEqual(res.returncode, 1)
        self.assertIn("trust this repo", res.stderr)
        self.assertEqual([c[1] for c in self.calls()], ["create", "wait"])

    def test_refused_start_names_the_terminal(self) -> None:
        res = self.dispatch(mode="refuse")
        self.assertEqual(res.returncode, 1)
        self.assertIn("term_1", res.stderr)

    def test_unknown_profile_opens_no_terminal(self) -> None:
        res = self.dispatch(profile="nope")
        self.assertEqual(res.returncode, 2)
        self.assertEqual(self.calls(), [])

    def test_claude_peer_gets_role_settings_shared_rules_and_env(self) -> None:
        out = subprocess.run([str(LAUNCHER), "slp-builder-sonnet", "--print"], capture_output=True, text=True).stdout
        for needle in ("build/orca/claude-builder/settings.json", "ROLE-MARKER: slp-claude-builder", "Tenant isolation is non-negotiable",
                       "MOBIO_GITFLOW_GUARD_MODE=soft", "--model claude-sonnet-5-6"):  # fmt: skip
            self.assertIn(needle, out)

    def test_souls_render_without_placeholders(self) -> None:
        for bot in ("lead", "supervisor"):
            out = subprocess.run([str(SLP_ORCA), "soul", bot], capture_output=True, text=True).stdout
            self.assertNotIn("<SLP_ROOT>", out)
            self.assertNotIn("paseo_", out)

    def harness(self, bot: str, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run([str(SLP_ORCA), "harness", bot, *extra], capture_output=True, text=True,
                              env={**os.environ, "SLP_BOTS_DIR": str(self.tmp)})  # fmt: skip

    def test_each_bot_gets_its_own_harness_and_keeps_other_settings(self) -> None:
        self.assertEqual(self.harness("lead").returncode, 2)  # bot not created yet
        seen = {}
        for bot, own, foreign in (("lead", "slp-peer-specs", "be-research"),
                                  ("supervisor", "slp-workstream-handoff", "be-git")):
            home = self.tmp / f"slp-{bot}"
            (home / ".claude").mkdir(parents=True)
            (home / "bot.json").write_text("{}")
            path = home / ".claude" / "settings.json"
            path.write_text('{"model": "keep"}')
            self.assertEqual(self.harness(bot).returncode, 0)
            self.assertEqual(path.read_text(), '{"model": "keep"}')  # dry run
            res = self.harness(bot, "--apply")
            self.assertEqual(res.returncode, 0, res.stderr)
            got = seen[bot] = json.loads(path.read_text())
            self.assertEqual(got["model"], "keep")
            self.assertEqual(got["env"]["MOBIO_GITFLOW_GUARD_MODE"], "soft")
            self.assertEqual((got["skillOverrides"]["orchestration"], got["skillOverrides"][foreign]), ("on", "off"))
            self.assertIn("Tenant isolation is non-negotiable", (home / ".claude/rules/slp-shared.md").read_text())
            self.assertFalse([p for p in (home / ".claude" / "rules").iterdir() if p.is_symlink()])
            self.assertNotIn("<SLP_ROOT>/", (home / "skills" / own / "SKILL.md").read_text())
            for copy in (home / "skills").glob("slp-*/SKILL.md"):
                self.assertNotIn("disable-model-invocation", copy.read_text().split("\n---")[0], copy)
                self.assertRegex(copy.read_text(), r"^---\n(.|\n)*?\n---\n")
            self.assertNotIn("write", self.harness(bot).stdout.split())  # second run changes nothing
        self.assertTrue((self.tmp / "slp-supervisor/skills/slp-be-sa-compass/SKILL.md").is_file())
        for key in ("skillOverrides", "hooks", "outputStyle"):
            self.assertNotEqual(seen["lead"][key], seen["supervisor"][key])

    def test_every_role_resolves_and_kit_checks_exist(self) -> None:
        sys.path.insert(0, str(ROOT / "lib"))
        import slp_orca_harness as lib
        for role, spec in yaml.safe_load((ROOT / "orca" / "harness.yaml").read_text()).items():
            self.assertTrue(lib.rules(role) and lib.style(role), role)
            for name in spec.get("skills") or []:
                lib.skill_dir(name)
            for check in [*(spec.get("block") or []), *(spec.get("warn") or [])]:
                self.assertTrue((Path.home() / ".claude/hooks/checks" / f"{check}.cjs").is_file(), check)

    def hook(self, name: str, *args: str, **payload: object) -> subprocess.CompletedProcess:
        runner = "node" if name.endswith("cjs") else "python3"
        return subprocess.run([runner, str(ROOT / "hooks" / name), *args], capture_output=True, text=True,
                              input=json.dumps(payload))  # fmt: skip

    def test_kit_checks_block_or_warn_per_role(self) -> None:
        def write(text: str, *args: str) -> subprocess.CompletedProcess:
            return self.hook("slp-kit-checks.cjs", *args, tool_name="Write",
                             tool_input={"file_path": "/repo/src/kpi.py", "content": text})
        secret = 'db_password = "hunter2hunter2"'
        self.assertEqual(write(secret, "--block", "secret-in-code").returncode, 2)
        self.assertEqual(write(secret, "--block", "", "--warn", "tenant-filter").stdout, "")
        warned = write("db.kpi.find(query)", "--block", "secret-in-code", "--warn", "tenant-filter")
        self.assertEqual(warned.returncode, 0)
        self.assertIn("tenant-filter", json.loads(warned.stdout)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(write("x = 1", "--block", "no-such-check").returncode, 1)  # reported, never blocking

    def test_reviewer_hears_about_an_invalid_review_at_once(self) -> None:
        path = self.tmp / ".slp" / "slices" / "s1" / "review.1.json"
        path.parent.mkdir(parents=True)
        path.write_text('{"verdict": "ok"}')
        self.assertEqual(self.hook("slp-review-json.py", tool_input={"file_path": str(path)}).returncode, 2)
        path.write_text(json.dumps({"slice_id": "s1", "round": 1, "verdict": "pass", "head_sha": "a" * 40,
                                    "base_ref": "b" * 40, "findings": []}))  # fmt: skip
        res = self.hook("slp-review-json.py", tool_input={"file_path": str(path)})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.hook("slp-review-json.py", tool_input={"file_path": "/x/a.py"}).returncode, 0)

    def test_mobio_rules_reach_only_worktrees_of_mobio_repos(self) -> None:
        loader = importlib.machinery.SourceFileLoader("slp_orca_agent", str(LAUNCHER))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(mod)
        base = self.tmp.resolve()
        mod.MOBIO_REPOS = base / "mobio"
        for repo, tree in (("mobio/a", "wt-a"), ("other/b", "wt-b")):
            git = ["git", "-C", str(base / repo), "-c", "user.name=t", "-c", "user.email=t@t"]
            subprocess.run(["git", "init", "-q", str(base / repo)], check=True)
            subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
            subprocess.run([*git, "worktree", "add", "-q", str(base / tree)], check=True, capture_output=True)
        self.assertTrue(mod.is_mobio(base / "wt-a"))
        self.assertTrue(mod.is_mobio(base / "mobio" / "a"))
        self.assertFalse(mod.is_mobio(base / "wt-b"))

    def test_guard_refuses_only_roleless_peers(self) -> None:
        def run(command: str) -> int:
            return subprocess.run(["python3", str(ROOT / "hooks" / "slp-orca-guard.py")], capture_output=True,
                                  text=True, input=json.dumps({"tool_input": {"command": command}})).returncode
        self.assertEqual(run("orca orchestration worker-start --spec x \\\n  --agent codex"), 2)
        self.assertEqual(run("orca orchestration worker-start --spec x --terminal t"), 0)
        self.assertEqual(run("orca orchestration worker-start --terminal t; claude --agent x"), 0)
        self.assertEqual(run("cd x && orca orchestration worker-start --agent=codex"), 2)
        self.assertEqual(run("orca orchestration reply --body 'never run worker-start --agent codex'"), 0)
        self.assertEqual(run("echo it's worker-start --agent"), 0)  # unparsable
        self.assertEqual(run("git push origin master"), 0)

    def test_supervisor_dispatches_only_its_own_peers(self) -> None:
        def run(command: str) -> int:
            return self.hook("slp-orca-guard.py", "--dispatch", "slp-advisor-sonnet",
                             tool_input={"command": command}).returncode
        self.assertEqual(run("/x/bin/slp-orca dispatch slp-builder-sonnet --worktree /w"), 2)
        self.assertEqual(run("/x/bin/slp-orca dispatch slp-advisor-sonnet --worktree /w"), 0)
        self.assertEqual(run("/x/bin/slp-orca profiles"), 0)


if __name__ == "__main__":
    unittest.main()
