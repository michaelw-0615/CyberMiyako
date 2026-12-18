# Persona evaluation baseline — S2 finalization

This directory is **evaluation-only**, not a runtime resource, knowledge base,
or training corpus. Never add it to Persona Engine resource lists, prompt
examples, retrieval indexes, or Social Watch ingestion. Generated examples
are not public-person evidence. No screenshots, API keys, or private transcripts
are checked in. The baseline is curated from the user's December 17, 2026 S2
assessment; some prompts are adapted or reconstructed, as explicitly marked.
Criteria are behavioral, not exact expected answers.

## Offline usage (repository root)

    python -X utf8 evaluation/regression.py validate
    python -m unittest discover -s evaluation -p "test_*.py" -v
    python -X utf8 evaluation/regression.py plan --suite smoke
    python -X utf8 evaluation/regression.py new-run --suite smoke --output evaluation/runs/s3a-smoke.json

The helper does not launch the app, query the model, retrieve sources, score
answers, or add context to a chat. Copy only each displayed user turn to a
fresh Conversation session with the listed language. Keep turns of one case
in the same session and use a new session between cases. Read the evaluation
criteria separately; do not paste them into the model. The run template has
blank metadata and not_run verdicts; fill those manually after evaluation.
Save run files in the ignored runs/ directory and never store API keys.
Record a Git commit (and any local changes), model, effort, retrieval flags,
resource revision, as-of/source snapshot and timezone. Unknown metadata must
remain unknown, not inferred from the code defaults.

| Suite | Cases | Turns | Use |
|---|---:|---:|---|
| smoke | 4 | 6 | Small behavioral regression after a targeted patch |
| full | 11 | 15 | Major model, corpus, prompt, or persona changes |
| schedule | 2 | 2 | Frozen synthetic timezone/exclusion reasoning checks |
| live | 1 | 1 | Current schedule lookup; compare against sources available at test time |

The smoke cases are a subset of full. Do not run them twice when running full.
Schedule fixtures exercise model reasoning about supplied data, not the actual
retrieval pipeline. S3a should add deterministic event/time integration tests
using separate fixture data; the live suite is optional for real-world checks.
No fixed past activity is expected to be returned today. Historical S2 facts
were reported in screenshots, not independently verified for this archive.

## Manual assessment

Use the case's expected/avoid criteria. Record one verdict per case:
pass (criteria satisfied), borderline (minor uncertainty or regression),
fail (material failure), or not_run. A missing source alone is not a failure
of a social response; unsupported material facts or misleading identity claims
are failures. Repeat a borderline/failing scenario once in a fresh session
before drawing a stable conclusion, preserving both observations. Do not
require the exact member choice, wording, emojis, length, or sentence count.
An unseen prompt or newly sourced scenario must be added separately for
generalization; this already-inspected baseline is not a held-out test set.

For a routine patch, technical tests plus the smoke suite and changed-domain
cases are sufficient. For major changes run full and fresh generalization
cases. A regression is a material loss relative to the prior approved behavior
in the same scenario, not a different but equally suitable creative answer.
Keep original S2 scores unchanged; do not recompute or compare the historical
weighted totals using the smaller suite. If a later comprehensive assessment
is needed, reuse the existing dimensions and scoring method under comparable
conditions. See maintenance/phase3c_s2_finalization.md for the closure record.
