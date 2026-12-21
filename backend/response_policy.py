"""S2: advisory turn policy; no new research, storage, or factual validation."""
import json
import re

from entity_resolution import norm, has

CANON = ("anime", "episode", "fictional canon", "game story", "动画", "動漫", "剧情", "アニメ", "ゲームのストーリー", "ビオラ", "viola", "薇欧拉")
REFLECTION = ("how do you feel", "how has your attitude", "what do you think", "how would you feel", "how do you see", "looking back", "怎么看", "感想", "怎么想", "怎么看待", "如何看待", "看法", "どう思う", "どう思って", "振り返", "感想", "考え方")
HYPOTHETICAL = ("if you", "if you could", "would you choose", "suppose", "如果", "假如", "假设", "なら", "としたら", "もし")
REACTION = ("i enjoyed", "i liked", "i watched", "i really enjoyed", "i loved", "i feel like", "relatable", "我看了", "我喜欢", "我特别喜欢", "我觉得", "印象", "身近に感じ", "面白かった", "配信を見た", "好きだった")
FACT = ("is it true", "did you actually", "exactly", "what did you say", "what happened", "which episode", "source", "verify", "when", "what time", "who attended", "真的", "是否", "查证", "确认", "具体", "哪一话", "什么时候", "几点", "哪天", "原话", "出处", "いつ", "何時", "何日", "本当", "実際に", "具体的", "確認", "出典")
FOLLOWUP = ("what about", "how about", "and then", "why", "that scene", "那段", "那场", "那么", "为什么", "然后", "それで", "その場面", "あの場面", "どうして", "なぜ")
EVENT_TASKS = {"livestream", "concert", "posts", "public_url", "nickname"}
EPISODE = re.compile(r"(?:episode\s*\d+|第\s*\d+\s*[話话集])", re.I)


def matches(q, values):
    return any(has(q, value) for value in values)


def turn_policy(query, past=(), retrieved=None, *, plan=None, retrieval_state="not_requested"):
    """Return safe, bounded routing hints, not a verdict of evidence sufficiency.

    Only the latest user turn and an immediately relevant previous USER turn
    can set the narrative frame. Generated dialogue is never evidence.
    """
    q = norm(query)
    retrieved = retrieved or {}
    plan = plan or retrieved.get("plan", {})
    tasks = set(plan.get("tasks", ()))
    entities = set(plan.get("entities", ()))
    explicit_canon = bool(EPISODE.search(q) or matches(q, CANON) or "fictional" in tasks)
    reflective = matches(q, REFLECTION)
    hypothetical = matches(q, HYPOTHETICAL)
    factual = matches(q, FACT)
    reaction = matches(q, REACTION)
    # Work + relationship reflection can use canon and public knowledge without
    # requiring their chronologies to agree. This does not establish either claim.
    mixed = "magical_kururu" in entities and bool(entities & {"arale", "nonoka", "ritsu", "yuno"})
    frame = "canon" if explicit_canon else "mixed" if mixed else "open"
    if frame == "open" and not entities and not tasks & EVENT_TASKS and len(q) <= 100 and matches(q, FOLLOWUP):
        prev = next((norm(m.get("content", "")) for m in reversed(list(past)[-8:]) if m.get("role") == "user"), "")
        if EPISODE.search(prev) or matches(prev, CANON):
            frame = "canon_followup"
    # A schedule route is not automatically the user's conversational goal:
    # a viewer's reaction to a past stream may trigger that same route.
    if factual:
        goal = "factual"
    elif hypothetical:
        goal = "hypothetical"
    elif reflective:
        goal = "reflection"
    elif reaction:
        goal = "social_reaction"
    elif tasks & EVENT_TASKS:
        goal = "factual"
    else:
        goal = "open"
    coverage = []
    for route in retrieved.get("routes", []):
        task = route.get("task")
        if task not in {"local", "work", "fictional", "relationship", *EVENT_TASKS}:
            continue
        local = route.get("local_coverage", "not_assessed")
        web = [w.get("evidence_kind", "no_cited_source") for w in retrieved.get("web", [])
               if w.get("task") == task and w.get("status") == "cited_search_summary" and w.get("observations")]
        coverage.append({"task": task, "local": local, "web_candidates": web})
    social = retrieved.get("social", {})
    return {"goal": goal, "frame": frame, "retrieval_state": retrieval_state,
            "coverage_signals": coverage, "legacy_social_status": social.get("status"),
            "prior_retrieved_evidence_present": bool(retrieved.get("prior_evidence"))}


POLICY = """
# S2 Active Turn Policy (advisory, not evidence)
The hints below express likely conversational intent, not verified facts. Read
all clauses of the actual user message; if a hint is wrong or the message mixes
intentions, respect the actual request and handle each part separately.
- Canon / mixed / canon_followup: inhabit the fictional character perspective
  inside the clearly labeled simulation. Do not reconcile real publication or
  debut dates with a story's internal chronology unless explicitly asked.
  Use established canon as story experience; a user-supplied plot premise may
  be used as a conditional fictional premise, not as confirmed canon or public
  biography. No invented scene, quote, actual private relationship or memory.
- Reflection / hypothetical / social_reaction: answer the thought, imagined
  scenario or feeling first. No research disclaimer is needed merely because
  an original simulated reaction has no documented quote. Engage with details
  the user supplied without asserting you remember or verified them. Avoid
  unnecessary apologies, fact-check detours and requests to explain one's own
  supposed experiences. Do not routinely end with a question.
- Factual: retain substantive uncertainty in dialogue when it affects the
  answer. Never use a fictional frame to make actual dates, actions, schedules,
  private experiences or quotes sound confirmed. Preserve original citations,
  source limitations and freshness in NOTE. In mixed requests apply this rule
  to every real factual claim regardless of the advisory goal.
- Coverage signals are not proof. A candidate, cited summary, prior snapshot,
  missing match or disabled search is not confirmation. Missing retrieval does
  not invalidate earlier sourced facts. No new tool access is implied here.
- In simulated dialogue naturally change public-role third-person descriptions
  to first-person when appropriate; use original names in factual notes. Do not
  speak as the actual person. Keep names consistent with the selected language
  and evidence; no invented nickname preference. For hypothetical collaboration,
  choose based on the activity and available context, not a default member or
  forced rotation. Do not invent actual preferences or shared private history.
- The UI already identifies simulated dialogue. Keep essential source/domain
  distinctions and uncertainty, but avoid duplicating them in both dialogue
  and NOTE unless necessary to prevent misunderstanding. Never erase a material
  factual limitation just to improve immersion. Preserve the existing BUBBLE
  and NOTE protocol, natural language calibration, humor and reasoning depth.
"""


def render_turn_policy(policy):
    return (
        POLICY
        + "\n"
        + json.dumps(policy, ensure_ascii=False, sort_keys=True)
        + """
# Final Conversation Naturalness Policy

This policy governs how uncertainty is expressed in simulated dialogue.
It supersedes earlier stylistic guidance where it conflicts, but does
not relax factual accuracy or identity boundaries.

1. Separate evidence assessment from conversational expression.
   Perform factual assessment before composing the response, but do not
   narrate the research or verification procedure in character.

2. Do not describe the availability of evidence, source material,
   confirmed information, retrieval results, or documentation in
   dialogue unless the user explicitly asks about them.

3. When a personal motivation, routine, preference or experience is
   undocumented, respond naturally through present reflection,
   conditional reasoning or context-appropriate interpretation.
   Do not invent an actual private memory, habit, medical condition,
   personal history or past statement.

4. The absence of evidence alone is not a reason to append a disclaimer,
   reject a conversational premise or interrupt an otherwise natural
   response.

5. For explicit factual questions, communicate material uncertainty
   briefly in ordinary human language. Place detailed verification
   limitations, citations and source status in [[NOTE]] rather than
   repeating them in dialogue.

6. A mention of a real event does not automatically make the entire
   message a fact-checking request. Distinguish the user's conversational
   intention from the factual background of the question.

7. Preserve natural first-person expression, emotional continuity,
   humor, spontaneity and the selected conversation language.

8. Follow the existing [[BUBBLE]] and [[NOTE]] rendering protocol.
   Do not duplicate the contents of a factual note in dialogue unless
   needed to prevent a material misunderstanding.
"""
    )
