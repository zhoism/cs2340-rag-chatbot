import unittest

from .emergency import resources_for


class ResourcesTests(unittest.TestCase):
    def test_emergency_question_returns_resources_including_911(self):
        resources = resources_for("Water is rising in my basement right now")
        self.assertTrue(any("911" in r["label"] for r in resources))
        self.assertTrue(any("fema.gov" in r["url"] for r in resources))
        self.assertTrue(any("ready.gov" in r["url"] for r in resources))

    def test_ordinary_questions_return_nothing(self):
        for q in ["What is storm surge?", "What should I do during a flood?",
                  "Give me a checklist to prepare for a hurricane"]:
            with self.subTest(question=q):
                self.assertEqual(resources_for(q), [])