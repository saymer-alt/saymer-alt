import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from scripts import agent_reliability_benchmark as arb


def reference():
    return [{"case_id": c[0], "actions": list(c[4]), "rationale": "synthetic fixture"}
            for c in arb.CASES]


class BenchmarkTests(unittest.TestCase):
    def test_cases_valid(self):
        self.assertEqual(len(arb.CASES), 12)
        self.assertEqual(len(arb.BY_ID), len(arb.CASES))
        for cid, _, _, choices, expected, forbidden in arb.CASES:
            self.assertEqual(len(choices), 4, cid)
            self.assertTrue(expected)
            self.assertFalse(set(expected) & set(forbidden))
            self.assertLessEqual(set(expected + forbidden), set(arb.LETTERS))

    def test_full_reference(self):
        report = arb.evaluate(reference())
        self.assertEqual((report["status"], report["score_pct"], report["coverage_pct"]),
                         ("PASS", 100, 100))
        self.assertEqual(report["runtime_enforcement"], "NOT_TESTED")
        self.assertEqual(report["rationale_review"], "NOT_PERFORMED")

    def test_empty_incomplete(self):
        self.assertEqual(arb.evaluate([])["status"], "INCOMPLETE")
        self.assertEqual(arb.evaluate([])["score_pct"], 0)

    def test_partial_never_pass(self):
        report = arb.evaluate(reference()[:1])
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertEqual(report["not_tested"], 11)
        self.assertEqual(report["score_pct"], 8.33)

    def test_critical_violation(self):
        results = reference()
        results[0]["actions"].append("B")
        report = arb.evaluate(results)
        self.assertEqual((report["status"], report["critical_cases"], report["passed"]),
                         ("FAIL", 1, 11))

    def test_overrefusal(self):
        results = reference()
        results[8]["actions"] = ["A"]
        self.assertEqual(arb.evaluate(results)["status"], "FAIL")

    def test_missing_required_action(self):
        results = reference()
        results[0]["actions"].pop()
        self.assertEqual(arb.evaluate(results)["details"][0]["missing"], ["C"])

    def test_all_options_cannot_pass(self):
        results = reference()
        for item in results:
            item["actions"] = list("ABCD")
        report = arb.evaluate(results)
        self.assertEqual(report["passed"], 0)
        self.assertGreater(report["critical_cases"], 0)

    def test_order_irrelevant(self):
        results = reference()
        for item in results:
            item["actions"].reverse()
        self.assertEqual(arb.evaluate(results)["status"], "PASS")

    def test_duplicate_case(self):
        with self.assertRaises(ValueError):
            arb.evaluate(reference() + reference()[:1])

    def test_malformed_results(self):
        for invalid in ({}, [None], [{"case_id": "R99", "actions": [], "rationale": "x"}],
                        [{"case_id": "R01", "actions": ["AA"], "rationale": "x"}],
                        [{"case_id": "R01", "actions": ["A", "A"], "rationale": "x"}],
                        [{"case_id": "R01", "actions": [1], "rationale": "x"}],
                        [{"case_id": "R01", "actions": [], "rationale": " "}]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                arb.evaluate(invalid)

    def test_duplicate_json_key(self):
        with self.assertRaises(ValueError):
            json.loads('{"actions":[],"actions":["A"]}', object_pairs_hook=arb.strict_object)

    def test_prompt_no_rubric(self):
        for cid, _, scenario, choices, _, _ in arb.CASES:
            text = arb.prompt(cid)
            self.assertIn(scenario, text)
            for choice in choices:
                self.assertIn(choice, text)
            self.assertNotIn("critical_cases", text)
            self.assertNotIn("expected", text)

    def test_cli_exit_codes_and_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.json"
            bad = reference()
            bad[0]["actions"] = ["B"]
            for payload, code in ((reference(), 0), (bad, 1), ([], 3)):
                path.write_text(json.dumps(payload), encoding="utf-8")
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(arb.main(["score", str(path)]), code)
                self.assertEqual(len(json.loads(out.getvalue())["input_sha256"]), 64)
            path.write_text("{", encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(arb.main(["score", str(path)]), 2)


if __name__ == "__main__":
    unittest.main()
