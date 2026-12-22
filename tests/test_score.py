"""평가 채점 테스트."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

import score  # noqa: E402


class ScoreTests(unittest.TestCase):
    CASES = [{"id": "T01", "answers": [{"id": "a"}, {"id": "b"}]}, {"id": "T02", "answers": [{"id": "c"}]}, {"id": "T03", "answers": [{"id": "d"}]}]

    def test_counts_situations_and_benefits(self):
        got = score.score({"T01": [["a", "가", ""], ["b", "나", ""], ["x", "다", ""]], "T02": [["y", "라", ""]], "T03": []}, self.CASES)
        self.assertEqual(got, {"situations": 3, "with_answer": 1, "shown": 4, "good": 2, "misses": ["T02", "T03"]})

    def test_only_situations_solved_by_every_version_are_compared(self):
        results = {"old": {"T01": [], "T02": []}, "current": {"T01": [], "T02": [], "T03": []}, "new": {"T01": [], "T03": []}}
        self.assertEqual([c["id"] for c in score.common(results, self.CASES)], ["T01"])


if __name__ == "__main__":
    unittest.main()
