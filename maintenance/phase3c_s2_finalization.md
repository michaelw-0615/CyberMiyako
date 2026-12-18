# Phase 3c — S2 finalization

- Review date: 2026-12-17 (user local date).
- Code baseline: feature/persona-engine at 068568afc2c35b3bb9d3dc271ba0513d334f84dd.
- Closure: **Conditionally Accepted; dialogue policy frozen.**
- Scope: record user assessment, preserve positive behavior, carry unresolved
  findings forward. This patch does not alter runtime or claim that every
  original S2 acceptance threshold was satisfied.

## Historical scores (user supplied; not rescored)

| Language | Narrative Integration | Graceful Fallback | Contextual Consistency | Equal-weight mean |
|---|---:|---:|---:|---:|
| CN | 4.5 | 3.5 | 4.5 | 4.167 |
| EN | 5 | 4.5 | 4 | 4.500 |
| JP | 5 | 5 | 4.5 | 4.833 |
| Mean | 4.833 | 4.333 | 4.333 | 4.500 |

The prior target was a language mean of at least 4.5 per dimension and a
minimum individual score of 4.0. Only narrative integration passed both.
GF and CC did not meet the aggregate target; CN GF also missed the minimum.
User clarification: low CN GF was mainly the failed schedule exclusion and
timezone grounding, not ordinary social fallback. Preserve the score and
record the diagnostic separately. Do not relabel this as an unconditional pass.

| Language | Persona Specificity | Language Naturalness | Emotional Dynamics | Reasoning Depth | Context Awareness | Factual Grounding | Message Organization | Reported total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CN | 4 | 4 | 3.5 | 5 | 4.5 | 4 | 4.5 | 4.15 |
| EN | 4.5 | 4.5 | 4 | 5 | 4.5 | 4 | 4.5 | 4.45 |
| JP | 4 | 4.5 | 3.5 | 5 | 4.5 | 4 | 4.5 | 4.25 |

Totals are copied as reported, not recalculated. Compared descriptively with
S1 Level 3, reasoning remained strong; CN language naturalness/emotional
dynamics and JP emotional dynamics declined. Different samples prevent a
controlled causal comparison. Positive behavior was not demonstrated to be
stable on every original metric. The user reported completing S2 testing;
original local test logs, model/effort settings and retrieval snapshot were
not supplied for this archive. No independent live repeat is asserted.

## Findings and disposition

| ID | Finding | Disposition |
|---|---|---|
| S2-F01 | CN early-waking response confused user-local time with JST evening | S3a: explicit user timezone, relative dates, normalized timestamps |
| S2-F02 | CN schedule exclusion returned the intended excluded collaboration; possible duplicates or reference confusion | S3a: event identity, evidence merging, exclusion and cross-turn references; inspect source/logs before attributing root cause |
| S2-F03 | EN CC 4.0 and overall CC below target | Carry as a regression watch item; add targeted reproduced failures if evidence becomes available; do not invent a cause |
| S2-F04 | EN episode 12 answer natural but user reported differences from plot | S3c: fine-grained verified canon, distinguish interpretation from events |
| S2-F05 | CN/JP serious reasoning can lose persona style/emotional variation | Phase 3d: compare public original speech/writing across registers; protect reasoning and avoid forced enthusiasm |
| S2-F06 | Dynamic coverage remains variable despite gains | S3b: source coverage and retrieval robustness, separate live diagnostics |

Preserve the CN Viola reflection, CN/EN/JP viewer-response fallback, CN/JP
collaboration reasoning and creative humor, and JP natural schedule presentation.
These are observed simulated dialogue behaviors, not verified real-person
statements. The user-supplied Japanese schedule screenshot distinguished two
events; this does not prove the cause of the CN failure. The proposed S3a
fixtures are synthetic, not a claim about current or independently verified
historical schedules.

## Handoff

1. Apply the finalization patch and run offline evaluator tests.
2. Archive this score record and the curated baseline in evaluation/.
3. Keep runtime files, profiles, KB, .env and database unchanged.
4. Record later changes in a local run record; never import the evaluation
   dataset into runtime prompts or train on it as authentic speech.
5. Start S3a with event/time resolution and its own automated integration tests;
   retain the unresolved items above until independently tested.
6. S3b addresses dynamic retrieval; S3c expands canon and relationship knowledge;
   Phase 3d builds corpus-based linguistic/emotional/cognitive alignment and
   independent generalization tests.

The original S2 implementation notes remain historical. The finalization
workflow in evaluation/README.md replaces earlier overlapping manual test
suggestions for future routine regressions, not the original S2 scores.
