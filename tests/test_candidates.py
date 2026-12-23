"""AI에게 보일 후보 목록 테스트. AI를 부르지 않는다."""
import sys
import unittest
from pathlib import Path
from unittest import mock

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
    # 지역 혜택으로 둔다. 전국 혜택은 말과 상관없이 대표 제도로 들어올 수 있다
    item("kinder", "유아학비 지원", "누리과정 부모부담 보육료", org="경기도 부천시", org_type="시군구"),
    item("alcohol", "중독관리통합지원센터", "알코올 도박 마약류 중독관리", org="경기도 부천시", org_type="시군구"),
    item("housework", "가사지원 서비스", "세탁과 가사간병", org="경기도 부천시", org_type="시군구"),
    item("allowance", "근로·자녀장려금", "일하는 가구에 드리는 난방비 보탬", org="국세청"),
    item("allowance2", "근로ㆍ자녀 장려금", "일하는 가구에 드리는 난방비 보탬", org="재정경제부", source="복지로"),
    # 맨 뒤에 두어 대표 제도에 들지 못하게 한다
    item("urgent", "긴급복지 생계지원", "갑자기 어려워진 집에 드리는 돈"),
    item("urgent_local", "긴급복지 생계지원", "갑자기 어려워진 집에 드리는 돈", org="경기도 부천시", org_type="시군구"),
    item("living", "생계급여", "생활비를 다달이 드리는 돈"),
    item("living2", "생계급여(맞춤형 급여)", "생활비를 다달이 드리는 돈", source="복지로"),
    item("young", "재난적 의료비 지원 사업", "큰 병원비", cond={"age": [0, 7], "flags": []}),
]
INDEX = gov.GovIndex(ITEMS)
URGENT = next(i for i, it in enumerate(ITEMS) if it["id"] == "urgent")


def build(**state):
    state = conditions.clean_state({"topic": "난방비", "region": ["경기도", "부천시"], "age": [70, 70], **state})
    return [INDEX.items[h.idx]["id"] for h in candidates.build(INDEX, matcher.rank(INDEX, state), state)]


class CandidateTests(unittest.TestCase):
    def test_everyday_words_reach_official_names(self):
        """'난방비'와 '에너지바우처'는 겹치는 글자가 없다"""
        self.assertNotIn("voucher", [INDEX.items[h.idx]["id"] for h in matcher.rank(INDEX, conditions.clean_state({"topic": "난방비"}))])
        self.assertIn("voucher", build())

    def test_a_short_word_inside_another_word_is_not_a_match(self):
        """'병원비' 속의 '원비'는 유치원비가 아니고, '기술' 속의 '술'은 술이 아니다"""
        self.assertNotIn("kinder", build(topic="병원비"))
        self.assertIn("kinder", build(topic="유치원비"))
        for topic in ("기술 교육", "무릎 수술비"):
            self.assertNotIn("alcohol", build(topic=topic), topic)
        self.assertIn("alcohol", build(topic="남편 술 문제"))
        self.assertNotIn("housework", build(topic="청소년 고민"))
        self.assertIn("housework", build(topic="집 청소"))

    def test_the_same_national_benefit_is_listed_once(self):
        """정부24와 복지로에 따로 실린 같은 제도. 이름만 보내면 AI가 구분할 수 없다"""
        self.assertEqual(len({"allowance", "allowance2"} & set(build(topic="장려금"))), 1)

    def test_popular_national_benefits_are_always_offered(self):
        self.assertIn("famous", build())

    def test_safety_net_is_always_offered(self):
        """"세금이 밀려 통장이 막혔어요"처럼 급한 말은 긴급복지와 글자가 겹치지 않는다"""
        for topic in ("난방비", "통장 압류", "긴급복지 생계지원"):
            with self.subTest(topic):
                self.assertEqual(build(topic=topic).count("urgent"), 1)
        self.assertNotIn("young", build(topic="통장 압류"))      # 나이가 어긋나면 안전망이라도 뺀다

    def test_safety_net_stays_within_the_letter_limit(self):
        state = conditions.clean_state({"topic": "난방비"})
        hits = candidates.build(INDEX, matcher.rank(INDEX, state), state)
        self.assertIn("urgent", [INDEX.items[h.idx]["id"] for h in hits])
        self.assertLessEqual(len("".join(candidates.describe(INDEX, hits))), candidates.LIMIT)

    def test_safety_net_survives_being_the_one_that_did_not_fit(self):
        """목록이 꽉 차 멈춘 바로 그 혜택이 안전망일 때 "이미 넣었다"고 여기면 안 된다"""
        state = conditions.clean_state({"topic": "난방비"})
        ranked = matcher.rank(INDEX, state)
        for limit in range(600, 1700, 10):
            with mock.patch.object(candidates, "LIMIT", limit):
                hits = candidates.build(INDEX, [*ranked[:20], matcher.Hit(URGENT, 1.0, {}), *ranked[20:]], state)
            self.assertEqual([h.idx for h in hits].count(URGENT), 1, limit)

    def test_customized_benefit_label_does_not_make_another_program(self):
        """정부24의 '생계급여'와 복지로의 '생계급여(맞춤형 급여)'는 같은 제도다"""
        got = build(topic="생계급여")
        self.assertEqual(len({"living", "living2"} & set(got)), 1)

    def test_one_program_run_by_two_offices_is_listed_once_with_the_detailed_one(self):
        """복지로에는 신청 기한과 대상이 없어, 정부24 쪽을 보여야 끝났는지 알 수 있다"""
        items = [item("card2", "통합문화이용권", "문화생활 카드", source="복지로", org="문화체육관광부 문화정책과", views=900), item("card", "통합문화이용권(문화누리카드)", "문화생활 카드", org="문화체육관광부"),
                 item("food2", "농식품바우처", "먹거리 카드", source="복지로", org="농림축산식품부 식생활과", views=900), item("food", "농식품바우처 지원", "먹거리 카드", org="한국농수산식품유통공사"),
                 item("care1", "의료급여 (요양비)", "의료비 카드"), item("care2", "의료급여 (대지급금)", "의료비 카드"), item("care3", "의료급여", "의료비 카드"),
                 item("job1", "일자리창출사업", "일자리 카드", org="고용노동부 과"), item("job2", "일자리창출(굿잡보증)", "일자리 카드", org="기술보증기금")]
        index = gov.GovIndex(items)
        state = conditions.clean_state({"topic": "카드"})
        got = [items[h.idx]["id"] for h in candidates.build(index, matcher.rank(index, state), state)]
        self.assertEqual(sorted(got), ["card", "care1", "care2", "care3", "food", "job1", "job2"])

    def test_words_of_two_names_are_not_read_together(self):
        """["주거급여", "행복주택"]을 붙이면 '여행'이 되고, ["배우자 출산휴가", "출산전후휴가"]를 붙이면 '가출'이 된다"""
        for names, trap in ((["주거급여", "행복주택"], "여행"), (["배우자 출산휴가", "출산전후휴가 급여"], "가출")):
            with self.subTest(names=names):
                self.assertNotIn(trap, candidates._words_in(names))
        self.assertIn("여행", candidates._words_in(["국내 여행"]))

    def test_short_words_inside_these_words_are_not_read(self):
        for said, trap in (("산모 신생아 건강관리비", "관리비"), ("치매국가책임제", "책"), ("어린이 사고 보험", "이사"), ("영어 학원비", "어학"), ("화장품", "화장"), ("전세계", "전세"), ("산책", "책"), ("사교육비", "교육비")):
            with self.subTest(said=said):
                self.assertNotIn(trap, candidates._words_in([said]))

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
