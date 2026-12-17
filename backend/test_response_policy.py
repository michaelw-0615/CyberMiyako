"""S2 offline routing regressions; model quality requires manual evaluation."""
from datetime import datetime, timezone
import unittest

from hybrid_retrieval import plan_query
from persona_engine import build_persona_prompt, MAX_PROMPT_CHARS
from response_policy import turn_policy, render_turn_policy

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)


class ResponsePolicyTests(unittest.TestCase):
    def hint(self, query, past=(), evidence=None, state="not_requested"):
        return turn_policy(query, past, evidence, plan=plan_query(query, past, NOW),
                           retrieval_state=state)

    def test_mixed_relationship_in_three_languages(self):
        for q in (
            "Speaking of Magical Kururu, Arale was a reader and is now your bandmate. How do you feel?",
            "《魔法露露》的读者阿拉蕾现在成了你的队友，你怎么看待这种关系？",
            "マジるるの読者だったあられさんが、今はメンバーだけど、どう思ってる？",
        ):
            with self.subTest(q=q):
                hint = self.hint(q)
                self.assertEqual(hint["frame"], "mixed")
                self.assertEqual(hint["goal"], "reflection")

    def test_canon_and_public_fact_are_independent_axes(self):
        for q in ("How do you feel about Viola in episode 12?",
                  "动画第12话与薇欧拉的告别，你有什么感想？",
                  "アニメ第12話のビオラとの別れを振り返ると、どう思う？"):
            hint = self.hint(q)
            self.assertEqual((hint["frame"], hint["goal"]), ("canon", "reflection"))
        self.assertEqual(self.hint("When did episode 12 air?")["goal"], "factual")
        self.assertEqual(self.hint("魔法露露的现实发行时间是什么时候？")["goal"], "factual")

    def test_missing_evidence_is_not_a_reason_to_reject_social_reaction(self):
        for q in ("I really enjoyed your last stream, you felt so relatable.",
                  "我特别喜欢你分享日常生活的部分。",
                  "この前の配信を見た。日常生活の話が面白かった。"):
            hint = self.hint(q, state="failed")
            self.assertEqual(hint["goal"], "social_reaction")
            self.assertEqual(hint["retrieval_state"], "failed")
        for q in ("Any upcoming livestreams?", "最近有直播计划吗？", "来週の配信予定ってある？"):
            self.assertEqual(self.hint(q, state="failed")["goal"], "factual")

    def test_current_event_candidates_not_confirmation(self):
        data = {"routes": [{"task": "livestream", "local_coverage": "candidate"}],
                "web": [{"task": "livestream", "status": "cited_search_summary",
                         "evidence_kind": "source_only_or_unclassified", "observations": [{}]}],
                "prior_evidence": [{"captured_at": NOW.isoformat()}]}
        hint = self.hint("Any upcoming livestreams?", evidence=data, state="returned")
        self.assertEqual(hint["coverage_signals"][0]["local"], "candidate")
        self.assertEqual(hint["coverage_signals"][0]["web_candidates"], ["source_only_or_unclassified"])
        self.assertTrue(hint["prior_retrieved_evidence_present"])
        self.assertNotIn("confirmed", str(hint))
        self.assertIn("Coverage signals are not proof", render_turn_policy(hint))

    def test_followup_uses_only_previous_user_turn(self):
        past = [{"role": "user", "content": "How do you feel about Viola in episode 12?"},
                {"role": "assistant", "content": "Invented dialogue"}]
        hint = self.hint("What about that scene?", past)
        self.assertEqual(hint["frame"], "canon_followup")
        self.assertNotIn("Invented dialogue", render_turn_policy(hint))
        self.assertEqual(self.hint("What about that scene?", past[1:])["frame"], "open")
        self.assertEqual(self.hint("Any upcoming livestreams?", past)["frame"], "open")

    def test_hypothetical_no_forced_member(self):
        q = "If you could work on a manga project with one of the other members, who would you choose?"
        hint = self.hint(q)
        self.assertEqual(hint["goal"], "hypothetical")
        self.assertIn("not a default member or", render_turn_policy(hint))
        self.assertNotIn("arale", str(hint))

    def test_prompt_budget_and_existing_boundaries(self):
        hint = self.hint("How do you feel?", state="disabled")
        prompt = build_persona_prompt("ja-JP") + render_turn_policy(hint)
        self.assertLess(len(prompt), MAX_PROMPT_CHARS)
        for text in ("A001 is a fictional", "[[BUBBLE]]", "[[NOTE]]",
                     "separate timelines", "not verified memories"):
            self.assertIn(text, prompt)


if __name__ == "__main__":
    unittest.main()
