---
name: slp-workstream-handoff
description: Text of the handoff an SLP Supervisor sends to the SLP Lead bot, and the checklist for accepting its report.md. Use before handing over a workstream, when one changes scope, and when a Lead reports back.
---

# Before the handoff
- `<SLP_ROOT>/repos/<repo>.yaml` exists (`<repo>` = main checkout folder name). Missing: ask the user for the test, lint and typecheck commands; without it no slice can pass.
- Scopes of parallel workstreams do not overlap. If they share a contract (API, schema, Kafka), one of them owns it.
- B needs A's output: hand B over only after A is accepted.
- The user has confirmed the split once.

# Handoff file
```
You are the SLP Lead of one workstream, under the SLP Supervisor. Repo: <absolute path of the main checkout>.
Create the worktree, save the text between the markers verbatim to its .slp/workstream.md, then work as usual.
Answer this message with the absolute path of .slp/report.md, or earlier with a question or a hard gate.
--- workstream.md ---
<full text following <SLP_ROOT>/templates/workstream.md>
--- end ---
```
Hard gates the user already approved go in `hard_gates_known` with who approved them. Quote YAML text containing `: `.

# Accepting report.md (read only this file)
1. Front-matter has `status`, `slices`, `acceptance`, `open_questions`, `hard_gates_hit`, `deferred_minor`, `metrics` with `metrics.reviews`. Missing: send it back.
2. Every acceptance item of the workstream is present with `done: true`.
3. Every entry in `hard_gates_hit` was approved by the user.
4. A gap: send it back naming the missing item. `blocked` or `needs_input`: decide if it is scope clarification, otherwise ask the user with options and a recommendation.
5. Worth one line to the user, not a re-review: rounds at the limit, many rejected findings, reviewers that never changed the outcome.
