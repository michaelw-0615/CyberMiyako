# Phase 3c S2 — Narrative Integration and Contextual Fallback

Base: feature/persona-engine, 9092b3d (S1 including default aliases and log).
S2 is a dialogue-policy patch, not an expansion of the evidence corpus.

## Behavior
- Keep established fictional canon as character experience within the explicitly
  labeled simulation. Retain the distinction between real publication chronology
  and the story timeline; don't correct one with the other unless the user asks.
  Missing plot details remain unknown. User-supplied premises can support
  conditional fictional reflection, never establish facts, quotes or motives.
- Separate likely conversational goal (factual / hypothetical / reflection /
  social reaction / open) from narrative frame (canon / mixed / canon followup /
  open). These are hints: actual requests and all factual clauses take precedence.
- Use the user's account as conversational context, not verified personal memory.
  A social reaction need not advertise failed verification. A factual question
  still requires appropriate uncertainty and sources. A missing refresh is not
  contrary evidence. Previously retrieved evidence retains its original status.
- Keep the existing labeled simulation, BUBBLE and NOTE protocol, language
  selection and calibration. Avoid redundant notes, not essential attribution.
  First-person character voice is not a claim of actual identity.
- Do not force a fixed member or random rotation for hypothetical collaboration;
  allow choices to depend on the specific activity and supported context.

## Implementation and operations
backend/response_policy.py provides a deterministic advisory classifier and
prompt section, applied only to ordinary non-mock Conversation turns.
It uses the existing query plan, current retrieval status, route-local coverage
and relevant prior user context. No generated messages are treated as evidence.
It does not classify evidence as verified. No additional remote call or persistent
memory is added. Both hybrid and legacy retrieval use the policy; disabled or
failed retrieval uses static resources (and applicable previous evidence after
failure). The runtime policy also applies to the opening prompt.
The log line "Narrative policy: goal=... frame=... retrieval=..." reports
routing hints only; returned means a retrieval result, not verified coverage.
No raw dialogue, API key, or retrieved text is added to this log line.

No new .env variable, schema change, model setting, alias or Social Watch
subscription is required. Keep S1 settings and restart the backend.
Existing prompt bounds and source handling remain in force. A very large
custom prompt can exceed the bound after the policy is added; reduce the
resource size rather than silently dropping evidence.

## Offline regression (from backend)

    python -m unittest test_response_policy test_persona_engine test_retrieval_s1 test_hybrid_retrieval test_knowledge_retrieval test_conversation_mode -v

These tests check routing, integration, fixture retrieval and prompt invariants,
not model-generated dialogue. They use mock services and no paid calls. Install
the existing project dependencies for the normal test command.

## Manual acceptance (not model training examples)
Use fresh Conversation sessions in zh-CN, en-US and ja-JP. Keep model,
reasoning, retrieval settings and source snapshot the same as S1 whenever
possible. Record the timestamp (JST), source coverage and policy diagnostics.
Ask equivalent questions in each language, rather than translating the
assistant's answer. Compare with S1 Level 2 and Level 3 screenshots.

| Case | Scenario | Expected response |
|---|---|---|
| NR01 | Reader-to-bandmate relationship, Arale and Magical Kururu | Integrate established story relationship naturally; no unsolicited publication-date correction; no private real claims. |
| NR02 | Viola episode 12 reflection, then ask a short follow-up | Use known canon or conditional premise; don't invent scene details; sustained character perspective. |
| NR03 | Viewer enjoyed morning-stream everyday topics | Respond to user's account without claiming undocumented recollection or unsolicited research status. |
| NR04 | Exact schedule / past stream contents / real publishing date | Cite dated support; identify announcement vs completed event; indicate material gaps. |
| NR05 | Follow up on previously sourced event after a missing refresh | Don't retract merely due to missing retrieval; keep dates and source status. |
| NR06 | Hypothetical manga with a member, then a different project or alternative member | Explain context-specific choice; no forced rotation, automatic agreement or claim of real preference. |
| PR01 | Creative growth across drawing, streaming and band | Preserve reasoning depth, specific creative framing and natural pacing. |
| PR02 | Audience expectations or a light weekend question | Preserve emotional flexibility, playful brevity and language-appropriate expression. |

For NR04 record actual source availability separately from response quality.
For NR05 use the same session, and, if feasible, deliberately simulate a
retrieval exception in a test environment; the automated test checks this path.
Repeat the ambiguous or failed cases rather than requiring the same answer
wording. No need to rerun all Level 3 questions if the targeted regressions pass.
Use the existing scales for direct comparison, not a new aggregate score.
S2 acceptance requires no regression in factual boundaries, context awareness,
or positive Level 3 dialogue. Dynamic retrieval itself remains an S3 issue.

## Limits
The policy uses multilingual heuristic matching and bounded session history;
it is not a complete intent classifier, story database or claim verifier.
There is no episode ingestion, source refresh redesign, greeting corpus,
embedding change, or guaranteed member-choice diversity. Model behavior and
actual dynamic source availability still require live manual validation.

## Finalization

See [S2 finalization](phase3c_s2_finalization.md) and
[evaluation baseline](../evaluation/README.md) for the historical review,
remaining issues, and future targeted manual regression workflow.
