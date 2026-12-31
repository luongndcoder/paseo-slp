"""Turns orca/harness.yaml into what one SLP role gets on Orca: settings, rules, skills, answer style."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
CLAUDE = Path.home() / ".claude"
RULE_DIRS = (CLAUDE / "rules-mobio", CLAUDE / "rules-ondemand")


class HarnessError(Exception):
    pass


def spec(role: str) -> dict[str, Any]:
    return yaml.safe_load((ROOT / "orca" / "harness.yaml").read_text())[role]


def kit_skills() -> Path | None:
    """The backend skills inside the installed mobio-kit package."""
    exe = shutil.which("mobio-kit")
    for parent in Path(exe).resolve().parents if exe else ():
        found = parent / "dist" / "templates" / "roles" / "backend" / "skills"
        if found.is_dir():
            return found
    return None


def skill_dir(name: str) -> tuple[Path, bool]:
    """(folder, is it a global skill). Global first: that copy may carry the owner's edits."""
    if (CLAUDE / "skills" / name / "SKILL.md").is_file():
        return CLAUDE / "skills" / name, True
    kit = kit_skills()
    if kit and (kit / name / "SKILL.md").is_file():
        return kit / name, False
    raise HarnessError(f"skill {name} is neither in {CLAUDE / 'skills'} nor in mobio-kit")


MANUAL_ONLY = re.compile(r"^disable-model-invocation:.*\n", re.M)


def needs_copy(name: str) -> bool:
    """The role needs its own copy: a kit skill that is not global, or a global one only the user may start."""
    folder, is_global = skill_dir(name)
    head = (folder / "SKILL.md").read_text().split("\n---", 1)[0]
    return not is_global or bool(MANUAL_ONLY.search(head))


def copy_skill(name: str, target: Path, renames: dict[str, str] | None = None) -> None:
    """Copy a skill so the role can start it by itself; `renames` maps skill names to the names the role sees."""
    folder = skill_dir(name)[0]
    shutil.copytree(folder, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("SKILL.md", "__pycache__", "*.bak-*"))
    head, body = (folder / "SKILL.md").read_text().split("\n---", 1)
    text = MANUAL_ONLY.sub("", head + "\n") + "---" + body
    text = re.sub(r"(?:~/|\$HOME/)?\.claude/skills/" + re.escape(name) + r"(?=/)", str(target), text)
    for old, new in (renames or {}).items():
        text = re.sub(rf"(?<![\w/-]){re.escape(old)}(?![\w-])", new, text)
    write(target / "SKILL.md", text)


def rules(role: str) -> dict[str, str]:
    """{file name: text without front-matter}"""
    out = {}
    for name in spec(role)["rules"]:
        path = next((d / f"{name}.md" for d in RULE_DIRS if (d / f"{name}.md").is_file()), None)
        if path is None:
            raise HarnessError(f"rule {name} not found in {RULE_DIRS[0]} or {RULE_DIRS[1]}")
        text = path.read_text()
        out[f"{name}.md"] = text.split("\n---", 1)[1].lstrip("-\n") if text.startswith("---") else text
    return out


def style(role: str) -> str:
    return (ROOT / "orca" / "styles" / f"{spec(role)['style']}.md").read_text()


def hooks(role: str) -> dict[str, list]:
    cfg = spec(role)
    guard = cfg.get("guard") or {}
    out: dict[str, list] = {}

    def add(event: str, matcher: str, *command: str) -> None:
        out.setdefault(event, []).append(
            {"matcher": matcher, "hooks": [{"type": "command", "command": shlex.join(command), "timeout": 15}]})

    if guard.get("roleless"):
        only = ["--dispatch", ",".join(guard["dispatch"])] if guard.get("dispatch") else []
        add("PreToolUse", "Bash", "python3", str(ROOT / "hooks" / "slp-orca-guard.py"), *only)
    if guard.get("review-json"):
        add("PostToolUse", "Write|Edit|MultiEdit", "python3", str(ROOT / "hooks" / "slp-review-json.py"))
    if cfg.get("block") or cfg.get("warn"):
        add("PreToolUse", "Bash|Edit|Write|MultiEdit", "node", str(ROOT / "hooks" / "slp-kit-checks.cjs"),
            "--block", ",".join(cfg.get("block") or []), "--warn", ",".join(cfg.get("warn") or []))
    return out


def skill_overrides(role: str) -> dict[str, str]:
    built = ROOT / "build" / "claude" / f"{role}.settings.json"
    if not built.is_file():
        raise HarnessError(f"{built} missing; run bin/slp-build first")
    known = set(json.loads(built.read_text())["skillOverrides"])
    known |= {p.parent.name for p in (CLAUDE / "skills").glob("*/SKILL.md")}
    wanted = [s for s in spec(role).get("skills") or [] if not needs_copy(s)]
    return {s: "on" if s in wanted else "off" for s in sorted(known | set(wanted))}


def write(path: Path, text: str) -> None:
    """Atomic: two peers of one role may start at the same time."""
    if path.is_file() and path.read_text() == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    tmp.write_text(text)
    tmp.replace(path)


def peer_text(role: str, mobio: bool) -> str:
    """Shared rules, the role's Mobio rules (Mobio repos only) and its answer style, for the system prompt."""
    parts = [(ROOT / "orca" / "shared-rules.md").read_text()]
    if mobio:
        parts += rules(role).values()
    return "\n\n".join([*parts, style(role)])


def claude_peer(role: str) -> tuple[Path, Path]:
    """(settings file, plugin folder with the skills that are not global), rebuilt at every start."""
    base = json.loads((ROOT / "build" / "claude" / f"{role}.settings.json").read_text())
    base["skillOverrides"] = skill_overrides(role)
    for event, entries in hooks(role).items():
        base["hooks"].setdefault(event, []).extend(entries)
    out = ROOT / "build" / "orca" / role
    write(out / "settings.json", json.dumps(base, indent=1))
    plugin = out / "plugin"
    write(plugin / ".claude-plugin" / "plugin.json", json.dumps({"name": "slp", "version": "1.0.0"}))
    for name in spec(role).get("skills") or []:
        if needs_copy(name):
            copy_skill(name, plugin / "skills" / name)
    return out / "settings.json", plugin


def opencode_env(role: str, mobio: bool) -> dict[str, str]:
    path = ROOT / "build" / "orca" / role / ("rules-mobio.md" if mobio else "rules.md")
    write(path, peer_text(role, mobio))
    return {"OPENCODE_CONFIG_CONTENT": json.dumps({"instructions": [str(path)]})}
