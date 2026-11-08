import unittest
from types import SimpleNamespace

from .prompts import STRATEGIES, build_prompt, classify

CHUNKS = [SimpleNamespace(text="Build A Kit > Water: one gallon per person per day")]


class ClassifyTests(unittest.TestCase):
    CASES = {
        "factual": ["How much water should I store per person?", "What is a hurricane watch?",
                    "hurricane category 3 wind speed",
                    "When should I call 911 during a hurricane?"],
        "explanation": ["Why do I need to turn around during a flood?", "How does a storm surge form?",
                        "What causes flash floods?"],
        "steps": ["How do I prepare my home for a hurricane?",
                  "What should I do if a flood warning is issued?"],
        "checklist": ["Give me a checklist for my emergency kit", "What should I pack in a go bag?",
                      "Help me make a plan for my family", "What goes in an emergency kit?",
                      "What should I buy right now before hurricane season?"],
        "emergency": ["Water is rising in my house and I'm trapped", "Someone is hurt and bleeding"],
    }

    def test_questions_map_to_expected_type(self):
        for expected, questions in self.CASES.items():
            for q in questions:
                with self.subTest(question=q):
                    self.assertEqual(classify(q).name, expected)

    def test_every_strategy_is_covered_by_a_case(self):
        self.assertEqual({s.name for s in STRATEGIES}, set(self.CASES))


class BuildPromptTests(unittest.TestCase):
    def test_prompt_changes_with_question_type(self):
        factual = build_prompt("How much water per person?", CHUNKS)
        steps = build_prompt("How do I prepare for a flood?", CHUNKS)
        self.assertIn(classify("How much water per person?").instructions, factual)
        self.assertIn(classify("How do I prepare for a flood?").instructions, steps)
        self.assertNotEqual(factual, steps)

    def test_grounding_rules_and_context_always_present(self):
        for q in ["How much water?", "Why do floods happen?", "I'm trapped"]:
            with self.subTest(question=q):
                prompt = build_prompt(q, CHUNKS)
                self.assertIn("ONLY the numbered context", prompt)
                self.assertIn("[1] Build A Kit > Water", prompt)
                self.assertIn(q, prompt)
