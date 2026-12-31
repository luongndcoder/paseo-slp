#!/usr/bin/env node
// PreToolUse hook: runs the mobio-kit checks chosen for one SLP role (orca/harness.yaml).
//   slp-kit-checks.cjs --block a,b --warn c,d
// WHY not the kit's guard-dispatch.cjs: it runs every check for everyone; here each role gets its own set, and a
// noisy check (tenant-filter flags `find(query)` and `str.find()`) can warn instead of stopping the loop.
"use strict";
const os = require("os");
const path = require("path");
const DIR = process.env.SLP_KIT_CHECKS || path.join(os.homedir(), ".claude", "hooks", "checks");
const list = (flag) => {
  const i = process.argv.indexOf(flag);
  return i < 0 ? [] : process.argv[i + 1].split(",").filter(Boolean);
};
let body = "";
process.stdin.on("data", (d) => (body += d));
process.stdin.on("end", () => {
  let raw;
  try { raw = JSON.parse(body); } catch { process.exit(0); }
  const ctx = { toolName: raw.tool_name || "", toolInput: raw.tool_input || {}, raw };
  const notes = [];
  const broken = [];
  const blocking = list("--block");
  for (const id of [...blocking, ...list("--warn")]) {
    let verdict;
    try {
      const check = require(path.join(DIR, `${id}.cjs`));
      if (!check.tools.includes(ctx.toolName)) continue;
      verdict = check.run(ctx);
    } catch (e) { broken.push(`${id}: ${e.message.split("\n")[0]}`); continue; }
    if (!verdict) continue;
    if (verdict.block && blocking.includes(id)) {
      process.stderr.write(`${verdict.message}\n`);
      process.exit(2);
    }
    const text = verdict.context || verdict.message;
    if (text) notes.push(verdict.block ? `CHECK THIS (not blocked, may be a false alarm): ${text}` : text);
  }
  if (notes.length) {
    process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: "PreToolUse", additionalContext: notes.join("\n") } }));
  }
  if (broken.length) { // exit 1: shown as a hook error, never stops the call
    process.stderr.write(`slp-kit-checks: did NOT run: ${broken.join("; ")}\n`);
    process.exitCode = 1;
  }
});
