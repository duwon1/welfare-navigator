import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent.parent / "eval")]

import grade  # noqa: E402

CASES = [{"id": f"P{n:02}", "first": f"첫말{n}", "full": f"사정{n}"} for n in range(1, 9)]
ITEMS = {f"WLF{n}": {"id": f"WLF{n}", "name": f"혜택{n}", "org": "보건복지부", "summary": "요약", "benefit": "내용", "target": "대상", "how_to_apply": "방문", "deadline": "상시", "source": "보조금24", "cond": {}}
         for n in range(1, 25)}


def hits(*numbers):
    return [[f"WLF{n}", f"혜택{n}", "전국"] for n in numbers]


# 상황마다 혜택 셋(위 칸 하나, 아래 칸 둘). 지금 사이트는 새 버전의 첫째와 같은 것 하나를 보였다
RESULTS = {"talks": [{"id": c["id"], "last": {"hits": hits(n * 3 - 2, n * 3 - 1, n * 3), "best": 1, "picked": 3}} for n, c in enumerate(CASES, 1)],
           "current": {c["id"]: hits(n * 3 - 2) for n, c in enumerate(CASES, 1)}}


class SheetTest(unittest.TestCase):
    def setUp(self):
        self.sheets, self.key = grade.make(RESULTS, CASES, ITEMS, seed="t", decoys=5)

    def test_every_grader_gets_every_benefit_once(self):
        want = sorted((c["id"], f"WLF{n * 3 - k}") for n, c in enumerate(CASES, 1) for k in (0, 1, 2))
        for grader in grade.GRADERS:
            rows = [(case, item) for name, ids in self.key.items() if name[0] == grader for case, item, decoy in ids.values() if not decoy]
            self.assertEqual(sorted(rows), want)
            self.assertEqual(sum(decoy for name, ids in self.key.items() if name[0] == grader for _, _, decoy in ids.values()), 5)

    def test_sheet_shows_nothing_but_the_guide_and_the_texts(self):
        for name, text in self.sheets.items():
            self.assertTrue(text.startswith(grade.GUIDE.read_text(encoding="utf-8")))
            self.assertIsNone(re.search(r"WLF|P0\d|버전|사이트|current|best", text))
            self.assertEqual(set(re.findall(r"^- `(\d+)`", text, re.M)), set(self.key[name]))

    def test_graders_cannot_compare_numbers(self):
        a, b = ({(c, i): number for name, ids in self.key.items() if name[0] == g for number, (c, i, _) in ids.items()} for g in "AB")
        self.assertLess(sum(a[k] == b.get(k) for k in a), len(a) / 2)

    def test_topic_words_of_bokjiro_are_not_shown_as_target(self):
        text = grade.describe({**ITEMS["WLF1"], "source": "복지로", "target": "주거"})
        self.assertIn("대상: 자료에 없음", text)


class CountTest(unittest.TestCase):
    def setUp(self):
        _, self.key = grade.make(RESULTS, CASES, ITEMS, seed="t", decoys=5)

    def votes(self, bad=lambda grader, case, item, decoy: decoy):
        return {name: {number: {"v": "안 맞음" if bad(name[0], *row) else "맞음", "why": "", "unsure": False} for number, row in ids.items()} for name, ids in self.key.items()}

    def test_counts_only_what_all_graders_accept(self):
        got = grade.count(RESULTS, self.key, self.votes(lambda g, case, item, decoy: decoy or (g == "B" and item == "WLF1")))
        self.assertEqual((got["all"]["top"], got["all"]["shown"], got["all"]["situations"], got["all"]["site"]), ((7, 8), (23, 24), (8, 8), (7, 8)))
        self.assertEqual(got["most"]["top"], (8, 8))
        self.assertEqual((got["decoys"], got["same"]), ({"A": 0, "B": 0, "C": 0}, (23, 24)))

    def test_situation_without_a_pick_counts_as_a_miss(self):
        empty = {**RESULTS, "talks": [{"id": "P01", "last": {"hits": hits(1, 2), "best": 0, "picked": 0}}, *RESULTS["talks"][1:]]}
        _, self.key = grade.make(empty, CASES, ITEMS, seed="t", decoys=5)
        self.assertEqual(grade.count(empty, self.key, self.votes())["all"]["situations"], (7, 8))

    def test_missing_vote_stops_the_count(self):
        votes = self.votes()
        votes["A1"].popitem()
        with self.assertRaises(ValueError):
            grade.count(RESULTS, self.key, votes)

    def test_grading_counts_the_version_before_too(self):
        hits = lambda *ids: [[i, i, ""] for i in ids]
        results = {"talks": [{"id": "P01", "last": {"hits": hits("a"), "picked": 1, "best": 1}}], "current": {"P01": hits("b", "a")}, "current_best": {"P01": 1}}
        key = {f"{g}{p}": ({"1": ["P01", "a", False], "2": ["P01", "b", False]} if p == 1 else {}) for g in "ABC" for p in (1, 2)}
        votes = {n: {i: {"v": "맞음" if i == "1" else "안 맞음"} for i in ids} for n, ids in key.items()}
        got = grade.count(results, key, votes)["all"]
        self.assertEqual((got["top"], got["site_top"], got["site"], got["site_situations"]), ((1, 1), (0, 1), (1, 2), (1, 1)))


if __name__ == "__main__":
    unittest.main()
