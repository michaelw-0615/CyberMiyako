# Phase 3c S1 — Retrieval Reliability

## Settings and alias registry

S1 does not require an embedding model, new credentials, or a database migration.
The checked-in knowledge/entity_aliases.defaults.json is loaded first.
Optional knowledge/alias.json and knowledge/entity_aliases.json files are merged
additively at backend startup. Existing files are not overwritten.
The accepted schema is an object keyed by entity ID, with canonical, kind,
and aliases (array of strings); for an existing ID only aliases are required.
An invalid optional file is reported and ignored; ambiguous matches are reported
instead of resolved arbitrarily. Restart after changing the local registry.
These mappings identify search entities and do not prove official translations,
nickname use, identity links, or relationships.

RETRIEVAL_DEBUG=true adds English diagnostic logs; these include configured
public search keywords, URLs, and knowledge headings, not raw chat or API keys.
Keep this disabled unless debugging. Existing retrieval toggles still apply.

## CLI (from backend)

    python -m hybrid_retrieval "《魔法露露》对阿拉蕾有什么影响？"
    python -m hybrid_retrieval "最近有什么直播安排？" --web
    python -m hybrid_retrieval "Any livestream plans for Miyako this week?" --as-of "2026-12-15T09:00:00+09:00" --social-db "PATH_TO_SNAPSHOT"

Without --web, no paid web call is made. --web is explicit opt-in independent
of LIVE_WEB_ENABLED. --as-of fixes the calendar reference, not the state of
remote services. Use an unchanged database snapshot and offline mode for
reproducible comparisons. The application still respects LIVE_WEB_ENABLED.
The CLI prints plan.resolved_entities / ambiguous_aliases, diagnostic registry
file statuses and hit headings, routes with source health and candidate counts,
and web status with URL specificity. A specific source candidate is not proof
of an event; a source-only result does not establish a schedule. Canceled,
stale, conflicting, extracted, or out-of-window records require qualification.
Web results are bounded as before (two requests, two tools per request).

Calendar windows use JST. A month/day without a year uses the current JST year;
this is a heuristic, not a complete natural-language date parser.
The cross-member scope includes official configured member sources; for a
specific member, other accounts must mention a matching name in text.
This improves recall but cannot infer unnamed or image-only participation.
No Social Watch write, refresh, or new source subscription is performed.

## Session evidence

S1 carries a bounded relevant previous retrieval snapshot (public cached
records and cited web summaries only), with its original dates and statuses.
It is process-local: up to 64 sessions, 6 snapshots per session, 6-hour TTL,
14,000 characters per snapshot, and at most one previous snapshot per turn.
Cleared on CONVERSATION, EXIT, deletion, and process restart. It is not a
permanent user memory and never treats generated messages as factual evidence.
New contradictory evidence should supersede older records; a failed refresh
alone should not trigger a correction. No claim-level verification is added.

## Tests

    python -m unittest test_retrieval_s1 test_hybrid_retrieval test_knowledge_retrieval test_persona_engine test_conversation_mode -v

The new tests use synthetic temporary SQLite records and fixed clocks, and do
not make API calls. Actual external coverage, persona response wording and
user-specific local registry content must be checked in the installed app.
S2 will address fallback expression, narrative integration, and segmentation.
