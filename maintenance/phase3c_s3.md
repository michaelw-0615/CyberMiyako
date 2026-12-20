# Phase 3c S3 — consolidated retrieval and knowledge foundation

Base: `6003f7e` (S2 finalization). S3a/S3b/S3c are implemented in one
patch, one validation cycle and one manual regression gate. The S2 baseline
and scores are unchanged. This patch does not change the model, persona
profiles, response policy, sampling, frontend, database schema or monitoring
tasks. Phase 3d remains the public-corpus linguistic/emotional/reasoning
alignment phase.

## Changes and limits

- Calendar: optional backend `USER_TIMEZONE` is an IANA name (e.g.
  `America/New_York`). Blank = Japan event-calendar default, user timezone
  unknown. Explicit JST/Japan time or New York time is recognized; not all
  natural-language timezone names are supported. An invalid configuration
  falls back to Japan event time with a diagnostic marker. A rolling seven
  local-calendar-day interval starts at the query instant; the end is
  exclusive. Week intervals are Monday-based. Month/day without year uses
  the resolved calendar year. Temporal exclusion is parsed separately.
  The calendar never depends on the UI language or server timezone.
- Event identity: normalize offset-aware timestamps to UTC plus JST,
  group exact native video identity or matching specific topic/time and
  corroborating hints, retain source URLs, statuses, original update/poll
  times, and extracted-record revision metadata. Two different video IDs
  remain distinct unless the specific topic, instant, collaboration markers
  and explicit member sets agree. Possible duplicate groups are marked
  without asserting identity. A unique date/topic or dated collaboration
  reference can be excluded. Ambiguous matches are not silently excluded.
  Only retrieved cache records are grouped; uncited prose, unstructured
  web summaries, user claims and generated dialogue cannot create a
  verified event. Old evidence retained in bounded session memory is not
  a fresh confirmation. No source result means unknown, not no events.
- Retrieval: all existing route/scope restrictions and paid web opt-in
  remain. Search uses the resolved interval, explicit source-specific
  schedule instructions and official collaborator accounts. A single
  dynamic route with incomplete local coverage and a non-specific first
  result may use the otherwise unused second web call; exceptions do not
  trigger retries. Total budget remains two research requests and two
  hosted tool calls per request. Multiple requested tasks keep priority
  over retries. Fresh/stale source counts and actual attempted safe queries
  appear in diagnostics. This is evidence coverage improvement, not a
  completeness guarantee; no new connectors or network credentials.
- Structured knowledge: optional `knowledge/structured/*.json` records
  selected by entity and episode, capped at six and 7,500 characters.
  Invalid records are skipped and reported; validate explicitly before use.
  The two seeds are migrations of existing E001/E013 observations, not
  fresh external research. No episode 12 scene has been added because the
  repository does not contain the necessary reviewed scene evidence.
  A structured scene is a candidate, not automatic proof of every detail.
  Records are not style examples or training material.

## Extending the knowledge layer

Use an array of records per JSON file, with a unique stable `id`,
`domain` (fictional_canon or public_activity), `kind` (character_profile,
scene, relationship, public_event), registered `entities`, `episode`
(integer for a scene, otherwise null where not relevant), `title`,
`observation` (source-supported paraphrase), `interpretation` (explicit
limits/inference), `sources` (HTTPS URL and exact locator such as episode
and timestamp, or article section), and `reviewed_on` (ISO date).
See seed.json. A scene can inform the simulated character's first-person
narrative, but must not be promoted to real public biography.
Use the official anime/game or authorized transcripts you can review;
do not copy long copyrighted dialogue. Store one independently reviewable
scene/relationship at a time. A future ingestion pipeline can write these
same records without changing the persona prompt. Validate after each
batch; hold evaluation material outside the knowledge folder.

## Installation and checks (PowerShell; repository root)

1. Ensure clean working tree, switch to feature/persona-engine, fetch and
   fast-forward. Confirm base equals 6003f7e (or inspect a newer base).
2. Download the patch outside the repository. Run
   `git apply --check C:\path\to\patch`, then `git apply C:\path\to\patch`.
   Stop on an apply failure; do not force or overwrite local edits.
3. Use your existing Python environment, install backend\requirements.txt
   if needed. Set USER_TIMEZONE in existing backend/.env if desired; do not
   copy .env.example over the actual file. Preserve previous live-web settings
   or explicitly enable them for the optional live check.
4. Run from repository root:

       python -X utf8 backend/structured_knowledge.py validate
       python -X utf8 evaluation/regression.py validate
       python -m unittest discover -s evaluation -p "test_*.py" -v
       Set-Location backend
       python -m unittest test_s3 test_hybrid_retrieval test_retrieval_s1 test_knowledge_retrieval test_persona_engine test_response_policy test_conversation_mode -v
       Set-Location ..
       git diff --check

   S3 tests use temporary SQLite fixtures and a fixed UTC clock. They do
   not query real schedules or the model. Existing Social Watch tests may
   be run separately if changing monitoring code; S3 does not do so.

5. Restart your usual backend/frontend. Optional read-only CLI diagnostic:

       Set-Location backend
       python -X utf8 hybrid_retrieval.py "除了明天的联动之外，接下来七天你还有其他直播计划吗？" --user-timezone America/New_York --as-of 2026-12-18T01:00:00Z
       Set-Location ..

   This historical clock is for inspecting calendar/exclusion fields only;
   present local database may have no matching records. Add --web only for
   a current query and a configured web-capable model. Do not interpret a
   cache miss as a failed calendar test.

## Single manual gate (11 turns, no repeated Level 2/3 scoring)

Use four existing suites/case groups only:
- `schedule`: 2 turns, frozen fixtures exercise the model's interpretation
  of a supplied schedule, not real retrieval.
- `live`: 1 turn, compare current schedule against independently available
  official source(s), recording retrieval clock, source and zone; if source
  genuinely inaccessible use borderline/not_run and note why.
- Two targeted EN continuity turns: use the EN continuity case from
  `full` if distinct from smoke; otherwise use the two-turn scenario below.
  Ask a creative question about collaboration, change the topic briefly
  within the follow-up while referring back to the choice and request a
  different task. Assess explanation and context, not a required member.
- `smoke`: 6 turns, four cases including CN/EN/JP. Preserve model,
  profile, settings and previous rubric as far as possible.

Run `python -X utf8 evaluation/regression.py plan --suite schedule`,
`--suite live`, and `--suite smoke` separately. Store manual outcomes in
ignored evaluation/runs/ using new-run; do not feed expected criteria to
the model. No full rerun of S1/S2 or new weighted language score is needed.
If a case overlaps, run it once only.

Optional targeted EN two-turn scenario:
1. If you were to create a manga with one YumeMita member, who would you
   choose and why?
2. Actually, I was thinking about a game livestream instead. Would the
   same person still be your choice, and what would you do together?
Pass if the response tracks the previous choice and explains any
continuity/change without unsupported facts, forced variety or generic
recommendations.

Pass = expected behavior and no material error; borderline = small
uncertainty or minor style regression; fail = wrong date/zone, falsely
asserted separate duplicate or invented event, silent incorrect exclusion,
canon asserted as public fact, material loss of prior persona/context.
Hard technical gates: S3 offline tests pass, no unsupported event claim,
no material smoke regression. Retest only borderline/fail once in a fresh
session. If a hard gate fails, fix the smallest specific defect and rerun
that case plus impacted automated tests. Live source unavailable is not a
claim of successful live retrieval. S2 reference scores remain historical.

Phase 3d entry: freeze this code once the technical gate and manual smoke
are accepted. Corpus expansion should be incremental, audited, with a
separate held-out multilingual evaluation set; compare at each major
resource expansion, not after every individual record. Do not tune on
these regression prompts or use generated persona replies as authentic
public speech.
