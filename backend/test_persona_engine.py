import hashlib
import unittest
from unittest.mock import patch
import persona_engine as engine


class PersonaRuntimeTests(unittest.TestCase):
    def test_required_sources(self):
        self.assertEqual(engine.missing_files(), [])
        self.assertEqual(engine.INSTRUCTION_FILES, ["persona/local_runtime.md"])
        prompt = engine.build_persona_prompt()
        for source in engine.REQUIRED_FILES:
            self.assertIn(f'"source": "{source}"', prompt)
        for source in ("PROJECT_INSTRUCTIONS.md", "SKILL.md",
                       "persona/rendering_protocol.md", "persona/interaction_protocol.md",
                       "maintenance/startup_prompt.md"):
            self.assertNotIn(f'"source": "{source}"', prompt)
        self.assertIn("[[BUBBLE]]", prompt)
        self.assertIn("[[NOTE]]", prompt)
        self.assertIn("do not themselves enable tools", prompt)
        self.assertIn("A001 is a fictional", prompt)

    def test_biography_conflict_removed(self):
        bio = (engine.PROJECT_ROOT / "knowledge/biography.md").read_text(encoding="utf-8")
        self.assertNotIn("an alias of Miyako Fuji", bio)
        self.assertNotIn("explicitly confirmed by the user", bio)
        self.assertEqual(
            bio,
            (engine.PROJECT_ROOT / "cloud_deployment/biography.md").read_text(encoding="utf-8"),
        )

    def test_status_matches_prompt(self):
        status = engine.persona_status()
        prompt = engine.build_persona_prompt()
        self.assertTrue(status["ready"])
        self.assertEqual(status["prompt_chars"], len(prompt))
        self.assertEqual(status["prompt_sha256"], hashlib.sha256(prompt.encode()).hexdigest())

    def test_calibration_language_selection(self):
        import json
        bank = json.loads((engine.PROJECT_ROOT / engine.CALIBRATION_EXAMPLES).read_text(encoding="utf-8"))
        for language, examples in bank.items():
            prompt = engine.build_persona_prompt(language)
            self.assertIn(examples[0]["user"], prompt)
            for other, other_examples in bank.items():
                if other != language:
                    self.assertNotIn(other_examples[0]["user"], prompt)
            self.assertIn(engine.CALIBRATION_RULES, prompt)
        default = engine.build_persona_prompt()
        for examples in bank.values():
            self.assertIn(examples[0]["user"], default)

    def test_status_failure(self):
        with patch.object(engine, "missing_files", return_value=["missing.md"]):
            self.assertFalse(engine.persona_status()["ready"])
        with patch.object(engine, "MAX_PROMPT_CHARS", 1):
            self.assertFalse(engine.persona_status()["ready"])
            with self.assertRaises(ValueError):
                engine.build_persona_prompt()


if __name__ == "__main__":
    unittest.main()
