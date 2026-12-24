"""AI에게 보일 후보 목록 테스트. AI를 부르지 않는다."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import candidates  # noqa: E402
import conditions  # noqa: E402
import gov  # noqa: E402
import matcher  # noqa: E402


def item(id, name, summary="", say=(), area=None, **values):
    return {"id": id, "name": name, "summary": summary, "target": "", "benefit": "", "org": "보건복지부", "org_type": "중앙행정기관",
            "views": 0, "source": "정부24", "cond": None, "category": "", "facts": {"say": list(say), "area": area}, **values}


ITEMS = [
    item("voucher", "에너지바우처", "냉방과 연탄, 등유를 살 수 있는 이용권", say=["난방비 걱정", "보일러 못 켜요"]),
    item("busan", "부산 난방비 추가", "난방비 보탬", org="부산광역시 중구", org_type="시군구"),
    item("bucheon", "부천 겨울나기", "난방비 보탬", org="경기도 부천시", org_type="시군구"),
    item("company", "공사 난방비", "난방비 보탬", org="부천도시공사", org_type="지방공기업", area=["경기도", "부천시"]),
    item("child", "어린이 난방비", "난방비 보탬", cond={"age": [0, 7], "flags": []}),
    item("famous", "기초연금", "매달 드리는 돈", views=900_000),
    *(item(f"heat{n}", f"난방비 보탬 사업 {n}", "겨울철 난방비 일부를 보태 드립니다. " * 6) for n in range(120)),
]
INDEX = gov.GovIndex(ITEMS)


def build(**state):
    state = conditions.clean_state({"topic": "난방비", "region": ["경기도", "부천시"], "age": [70, 70], **state})
    return [INDEX.items[h.idx]["id"] for h in candidates.build(INDEX, matcher.rank(INDEX, state), state)]


class CandidateTests(unittest.TestCase):
    def test_everyday_words_reach_official_names_by_what_the_ai_wrote(self):
        """'보일러'와 '에너지바우처'는 겹치는 글자가 없다. 미리 읽은 AI가 적은 말로 이어진다"""
        self.assertEqual(build(topic="보일러"), ["voucher"])

    def test_letters_that_come_together_reach_more(self):
        """'에너지'로 찾은 혜택들에 '등유'가 자주 나오면, 이름에 '에너지'가 없는 등유 혜택도 찾는다"""
        index = gov.GovIndex([*(item(f"e{n}", f"에너지 카드 {n}", "등유 구입") for n in range(3)), *(item(f"w{n}", f"겨울 보탬 {n}", "등유 구입") for n in range(3)), *(item(f"x{n}", f"문화 체육 {n}") for n in range(30))])
        state = conditions.clean_state({"topic": "에너지"})
        got = [index.items[h.idx]["id"] for h in candidates.build(index, matcher.rank(index, state), state)]
        self.assertEqual((set(got[:3]), set(got[3:])), ({"e0", "e1", "e2"}, {"w0", "w1", "w2"}))

    def test_nothing_is_offered_without_a_reason(self):
        self.assertNotIn("famous", build())

    def test_benefits_that_do_not_fit_stay_out(self):
        got = build()
        self.assertNotIn("busan", got)            # 다른 지역
        self.assertNotIn("child", got)            # 나이가 어긋남
        self.assertFalse({"bucheon", "company"} & set(build(region=None)))      # 사는 곳을 모르면 지역 혜택은 기다린다
        self.assertNotIn("company", build(region=["서울특별시", ""]))
        self.assertLessEqual({"bucheon", "company"}, set(got))

    def test_list_fits_the_letter_limit_without_repeats(self):
        got = build()
        state = conditions.clean_state({"topic": "난방비"})
        rows = candidates.describe(INDEX, candidates.build(INDEX, matcher.rank(INDEX, state), state))
        self.assertLessEqual(len("".join(rows)), candidates.LIMIT)
        self.assertEqual(len(got), len(set(got)))
        self.assertGreater(len(got), 20)

    def test_only_the_first_few_are_described_in_full(self):
        hits = [matcher.Hit(n, 1.0, {}) for n in range(6, 16)]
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
