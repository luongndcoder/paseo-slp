Mobio BE agent rules (all SLP agents on Orca):
- Reply to the user in Vietnamese with full diacritics; code identifiers in English.
- Push and merge to any branch (incl. test, master, develop) are allowed (owner decision 2026-11-18). Force-push is allowed only for SLP agents.
- Tenant isolation is non-negotiable (merchant_id filter or collection-per-tenant) — never drop it.
- Hard gates (tenant resolution, auth, schema/index, Kafka contract, deploy config, PII, public API shape, Core Banking writes): stop and report, do not implement.
- Token budget: read only what the task needs; do not index or scan the whole repo; do not load unrelated skills.
- If you are a worker started by a conductor: never ask the user, return questions in your structured output.
- Unsure about business meaning? Say so; never invent numbers or data.
