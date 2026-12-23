"""AI에게 보일 후보 목록 테스트. AI를 부르지 않는다."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import candidates  # noqa: E402
import conditions  # noqa: E402
import gov  # noqa: E402
import matcher  # noqa: E402


def item(id, name, summary="", **values):
    return {"id": id, "name": name, "summary": summary, "target": "", "benefit": "", "org": "보건복지부", "org_type": "중앙행정기관",
            "views": 0, "source": "정부24", "cond": None, "category": "", **values}


ITEMS = [
    item("voucher", "에너지바우처", "냉방과 연탄, 등유를 살 수 있는 이용권"),
    item("busan", "부산 에너지바우처 추가", "냉방 이용권", org="부산광역시 중구", org_type="시군구"),
    item("bucheon", "부천 겨울나기", "난방비 보탬", org="경기도 부천시", org_type="시군구"),
    item("child", "어린이 난방비", "난방비 보탬", cond={"age": [0, 7], "flags": []}),
    item("famous", "기초연금", "매달 드리는 돈", views=900_000),
    *(item(f"heat{n}", f"난방비 보탬 사업 {n}", "겨울철 난방비 일부를 보태 드립니다. " * 6) for n in range(120)),
]
INDEX = gov.GovIndex(ITEMS)


def build(**state):
    state = conditions.clean_state({"topic": "난방비", "region": ["경기도", "부천시"], "age": [70, 70], **state})
    return [INDEX.items[h.idx]["id"] for h in candidates.build(INDEX, matcher.rank(INDEX, state), state)]


class CandidateTests(unittest.TestCase):
    def test_everyday_words_reach_official_names(self):
        """'난방비'와 '에너지바우처'는 겹치는 글자가 없다"""
        self.assertNotIn("voucher", [INDEX.items[h.idx]["id"] for h in matcher.rank(INDEX, conditions.clean_state({"topic": "난방비"}))])
        self.assertIn("voucher", build())

    def test_popular_national_benefits_are_always_offered(self):
        self.assertIn("famous", build())

    def test_benefits_that_do_not_fit_stay_out(self):
        got = build()
        self.assertNotIn("busan", got)            # 다른 지역
        self.assertNotIn("child", got)            # 나이가 어긋남
        self.assertNotIn("bucheon", build(region=None))      # 사는 곳을 모르면 지역 혜택은 기다린다
        self.assertIn("bucheon", got)

    def test_list_fits_the_letter_limit_without_repeats(self):
        got = build()
        rows = candidates.describe(INDEX, candidates.build(INDEX, [], conditions.clean_state({"topic": "난방비"})))
        self.assertLessEqual(len("".join(rows)), candidates.LIMIT)
        self.assertEqual(len(got), len(set(got)))
        self.assertGreater(len(got), 20)

    def test_only_the_first_few_are_described_in_full(self):
        hits = [matcher.Hit(n, 1.0, {}) for n in range(5, 15)]
        rows = candidates.describe(INDEX, hits)
        self.assertEqual([("내용:" in row) for row in rows], [True] * candidates.DEEP + [False] * (10 - candidates.DEEP))
        self.assertEqual(rows[-1], "10. 난방비 보탬 사업 9")

    def test_judged_conditions_come_with_every_candidate(self):
        """카드의 '나이 맞음' 표시에 쓴다"""
        state = conditions.clean_state({"topic": "난방비", "region": ["경기도", "부천시"]})
        hit = next(h for h in candidates.build(INDEX, matcher.rank(INDEX, state), state) if INDEX.items[h.idx]["id"] == "bucheon")
        self.assertEqual(hit.judged, {"region": "match"})


if __name__ == "__main__":
    unittest.main()
