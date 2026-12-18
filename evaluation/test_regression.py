import copy
import unittest
import regression


class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.data = regression.load_baseline()

    def test_suites_and_smoke(self):
        for suite in regression.SUITES:
            self.assertTrue(regression.select(self.data, suite))
        smoke = regression.select(self.data, "smoke")
        self.assertEqual({c["language"] for c in smoke}, regression.LANGUAGES)
        self.assertEqual(sum(len(c["turns"]) for c in smoke), 6)

    def test_duplicate_id_rejected(self):
        data = copy.deepcopy(self.data)
        data["cases"].append(data["cases"][0])
        with self.assertRaises(ValueError):
            regression.validate(data)

    def test_empty_turn_rejected(self):
        data = copy.deepcopy(self.data)
        data["cases"][0]["turns"] = [""]
        with self.assertRaises(ValueError):
            regression.validate(data)

    def test_run_template_unscored(self):
        run = regression.new_record(self.data, "smoke")
        self.assertEqual(run["baseline_id"], self.data["baseline_id"])
        self.assertIsNone(run["model"])
        self.assertTrue(all(r["verdict"] == "not_run" for r in run["results"]))

    def test_schedule_separate_from_live(self):
        self.assertTrue(all(c["provenance"] == "synthetic_fixture" for c in regression.select(self.data, "schedule")))
        self.assertFalse({c["id"] for c in regression.select(self.data, "schedule")} & {c["id"] for c in regression.select(self.data, "live")})


if __name__ == "__main__":
    unittest.main()
