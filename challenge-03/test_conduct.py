import json
import unittest
from pathlib import Path
from conduct import score_band, score_deeds, verdict_record


class ConductTests(unittest.TestCase):
    def setUp(self):
        self.bo = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8-sig"))

    def test_score_from_all_deeds(self):
        self.assertEqual(score_deeds(self.bo["deeds"]), 50)
        self.assertEqual(score_deeds([{"points":-15}, {"points":11}]), -4)
        self.assertEqual(score_deeds([]), 0)

    def test_band_boundaries(self):
        for value, band in [(39,"naughty"),(40,"grey"),(41,"grey"),(59,"grey"),(60,"grey"),(61,"nice")]:
            with self.subTest(value=value):
                self.assertEqual(score_band(value),band)

    def test_operator_path(self):
        score = score_deeds(self.bo["deeds"])
        self.assertEqual(verdict_record(self.bo,score,"naughty","operator"), {
            "childId":"C-104","child":"Bo","score":50,"band":"grey","verdict":"naughty",
            "decidedBy":"operator","giftBudget":0})

    def test_timeout_path(self):
        score = score_deeds(self.bo["deeds"])
        self.assertEqual(verdict_record(self.bo,score,"nice","timeout"), {
            "childId":"C-104","child":"Bo","score":50,"band":"grey","verdict":"nice",
            "decidedBy":"timeout","giftBudget":100})

    def test_budget_depends_on_verdict(self):
        self.assertEqual(verdict_record(self.bo,52,"nice","operator")["giftBudget"],100)

    def test_invalid_payload(self):
        with self.assertRaises(ValueError):
            verdict_record(self.bo,45,"unknown","operator")


if __name__ == "__main__":
    unittest.main()
