"""Offline tests for the scoring of the stress test."""

import sys
import unittest
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(BACKEND), str(BACKEND / "eval")]

import run_stress
from citations import Evidence

EVIDENCE = {"q": [Evidence("D1", "The model has 8 heads.")]}
PAIR = {"id": "s1", "question_id": "q", "original": "It has 8 heads.", "changed": "It has 9 heads.",
        "error_type": "number", "wrong_term_in_evidence": False}


def record(sentence, label="supported", ids=("D1",), error=""):
    claim = {"claim": sentence, "kind": "fact", "is_main": True, "label": label,
             "evidence_ids": list(ids), "quote": sentence, "fix": ""}
    return {"claims": [] if error else [claim], "error": error}


class StressTest(unittest.TestCase):
    def score(self, original, changed):
        rows = run_stress.score([PAIR], EVIDENCE, {("s1", "original"): original,
                                                   ("s1", "changed"): changed})
        return rows, run_stress.report(rows)

    def test_guard_catches_what_the_judge_misses(self):
        rows, text = self.score(record(PAIR["original"]), record(PAIR["changed"]))
        self.assertEqual([(r["judge"], r["guard"]) for r in rows], [(False, False), (False, True)])
        self.assertIn("only the guard: {'caught': 1, 'false alarms': 0}", text)
        self.assertIn("keep the guard log-only", text)

    def test_guard_is_scored_even_if_the_judge_flags_the_claim(self):
        rows, text = self.score(record(PAIR["original"]),
                                record(PAIR["changed"], "partially_supported"))
        self.assertEqual((rows[1]["judge"], rows[1]["guard"]), (True, True))
        self.assertIn("delete the guard", text)  # it adds nothing: 0 against 0

    def test_errors_are_neither_caught_nor_missed(self):
        rows, text = self.score(record(PAIR["original"]), record("", error="timeout"))
        self.assertIsNone(rows[1]["judge"])
        self.assertIn("errors: 1 of 2", text)
        self.assertIn("caught 0/0", text)

    def test_the_claims_file(self):
        pairs = run_stress.read(run_stress.CLAIMS)
        self.assertEqual(Counter(p["error_type"] for p in pairs),
                         {"number": 8, "date": 4, "name": 8, "opposite": 5, "added_detail": 5})
        self.assertEqual(sum(p["wrong_term_in_evidence"] for p in pairs), 13)
        for p in pairs:
            self.assertNotEqual(p["original"], p["changed"])
            self.assertNotIn("evidence", p)  # the full text must not be committed


if __name__ == "__main__":
    unittest.main()
