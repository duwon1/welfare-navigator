"""조건 검사와 혜택 비교 테스트."""
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import conditions  # noqa: E402
import gov  # noqa: E402

ALL_LIFE = sorted(conditions.GROUPS["life"])


def item(age=None, flags=(), org="보건복지부", org_type="중앙행정기관", cond=True):
    return {"org": org, "org_type": org_type, "cond": {"age": age, "flags": list(flags)} if cond else None}


def state(**values):
    return conditions.clean_state(values)


class AgeTests(unittest.TestCase):
    def test_age_ranges(self):
        for mine, target, expected in (([28, 28], [19, 34], "match"), ([40, 40], [19, 34], "mismatch"),
                                       ([30, 39], [19, 34], "unknown"), ([28, 28], None, "unknown"),
                                       ([28, 28], [0, 120], "open")):
            with self.subTest(mine=mine, target=target):
                self.assertEqual(conditions.judge(item(age=target, flags=["JA0322"]), state(age=mine))["age"], expected)

    def test_birth_topic_never_excludes_by_age(self):
        baby = item(age=[0, 1], flags=["JA0303"])
        self.assertEqual(conditions.judge(baby, state(age=[35, 35]))["age"], "mismatch")
        for birth in (state(age=[35, 35], topic="아기가 태어났어요"), state(age=[35, 35], terms=["보육료"]),
                      state(age=[35, 35], status={"newborn": True}), state(age=[35, 35], status={"pregnant": True})):
            self.assertEqual(conditions.judge(baby, birth)["age"], "unknown")


class StatusTests(unittest.TestCase):
    def judge(self, flags, **status):
        return conditions.judge(item(flags=flags), state(status=status))

    def test_yes_matches_listed_status(self):
        self.assertEqual(self.judge(["JA0327", "JA0326"], job_seeking=True), {"job_seeking": "match"})

    def test_yes_without_the_flag_is_unknown(self):
        self.assertEqual(self.judge(["JA0326"], job_seeking=True), {"job_seeking": "unknown"})

    def test_no_excludes_only_single_target(self):
        self.assertEqual(self.judge(["JA0327"], job_seeking=False), {"job_seeking": "mismatch"})
        self.assertEqual(self.judge(["JA0327", "JA0326"], job_seeking=False), {"job_seeking": "unknown"})

    def test_benefit_for_everyone_is_open(self):
        for flags in (ALL_LIFE, ["JA0322"]):
            for answer in (True, False):
                self.assertEqual(self.judge(flags, job_seeking=answer), {"job_seeking": "open"})

    def test_unrelated_group_is_open_but_missing_data_is_unknown(self):
        self.assertEqual(self.judge(["JA0322"], business=True), {"business": "open"})
        self.assertEqual(self.judge([], business=True), {"business": "unknown"})
        self.assertEqual(conditions.judge(item(cond=False), state(status={"business": True}, age=[28, 28])),
                         {"business": "unknown", "age": "unknown"})

    def test_income(self):
        for flags, expected in ((["JA0201", "JA0202"], "match"), (["JA0205"], "unknown"),
                                (["JA0201", "JA0202", "JA0203", "JA0204", "JA0205"], "open")):
            self.assertEqual(conditions.judge(item(flags=flags), state(income=2)), {"income": expected})


class IncomeLimitTests(unittest.TestCase):
    """자료의 소득 칸은 다섯 구간뿐이라, 글에 적힌 기준(32%, 60%)이 있으면 그것으로 비교한다"""
    def judge(self, text, flags=("JA0201",), name="지원", **values):
        one = {**item(flags=flags), "name": name, "summary": "", "target": text, "benefit": "", "views": 0}
        gov.GovIndex([one])
        return conditions.judge(one, state(**values))["income"]

    def test_the_written_limit_decides_inside_a_bracket(self):
        both = ("JA0201", "JA0202")
        for text, flags, percent, expected in (("기준 중위소득 32% 이하", ("JA0201",), 45, "unknown"), ("기준 중위소득 32% 이하", ("JA0201",), 32, "match"), ("중위소득 60%이하 청년", both, 70, "unknown"),
                                               ("중위소득 60% 이내", both, 60, "match"), ("중위소득 150% 이하", ("JA0201", "JA0202", "JA0203", "JA0204"), 180, "unknown"), ("소득 기준 있음", both, 70, "match")):
            with self.subTest(text=text, percent=percent):
                self.assertEqual(self.judge(text, flags, percent=percent), expected)

    def test_a_bracket_chosen_by_button_must_fit_entirely(self):
        self.assertEqual([self.judge("중위소득 60% 이하", ("JA0201", "JA0202"), income=n) for n in (1, 2)], ["match", "unknown"])

    def test_several_or_lower_limits_are_left_to_the_bracket(self):
        for text in ("1종 중위소득 30% 이하, 2종 중위소득 40% 이하", "중위소득 30% 초과"):
            with self.subTest(text=text):
                self.assertEqual(self.judge(text, percent=45), "match")

    def test_basic_benefits_without_a_number_use_the_known_limit(self):
        for name, limit in (("생계급여", 32), ("의료급여 (의료급여)", 40), ("주거급여 (맞춤형 급여)", 48)):
            with self.subTest(name=name):
                self.assertEqual([self.judge("선정 기준 이하", name=name, percent=p) for p in (limit, limit + 1)], ["match", "unknown"])


class FamilyTests(unittest.TestCase):
    def test_family_size_tells_whether_one_lives_alone(self):
        alone = item(flags=["JA0404"])
        for values, expected in (({"household": 1}, {"single_household": "match"}), ({"household": 3}, {"single_household": "mismatch"}), ({}, {})):
            with self.subTest(values=values):
                self.assertEqual(conditions.judge(alone, state(**values)), expected)
        self.assertNotIn("single_household", state(household=1)["status"])      # 화면의 조건 표시는 "가족 1명" 하나면 된다
        for said in (True, False):                # 전에 한 말과 겹치거나 어긋나면 가족 수를 믿는다
            self.assertEqual(state(household=1, status={"single_household": said, "no_house": True})["status"], {"no_house": True})

    def test_a_guess_from_the_family_size_is_not_shown_as_something_to_check(self):
        """네 식구라고 말한 사람의 카드에 '1인가구 확인 필요'가 붙으면 못 알아들은 것처럼 보인다"""
        self.assertEqual(conditions.judge(item(cond=False), state(household=4)), {})
        self.assertEqual(conditions.judge(item(cond=False), state(status={"single_household": False})), {"single_household": "unknown"})      # 직접 답한 것은 전과 같다

    def test_family_size(self):
        for values, expected in (({"household": 3}, 3), ({"status": {"single_household": True}}, 1), ({"status": {"single_household": False}}, None), ({}, None)):
            with self.subTest(values=values):
                self.assertEqual(conditions.household_size(state(**values)), expected)


class ChildTests(unittest.TestCase):
    def test_parents_age_does_not_hide_benefits_for_the_child(self):
        for topic in ("양육비", "아이 돌봄", "어린이집", "유치원비", "기저귀 값", "분유", "아동수당", "부모급여", "출산"):
            with self.subTest(topic=topic):
                self.assertEqual(conditions.judge(item(age=[0, 7]), state(topic=topic, age=[35, 35])), {"age": "unknown"})
        self.assertEqual(conditions.judge(item(age=[0, 7]), state(topic="월세", age=[35, 35])), {"age": "mismatch"})

    def test_asking_about_pregnancy_needs_a_birth_topic(self):
        self.assertEqual([conditions.about_birth(state(topic=t)) for t in ("임신 검진", "유치원비", "아동수당")], [True, False, False])


class RegionTests(unittest.TestCase):
    def test_regions(self):
        bucheon, sungdong = ("경기도 부천시", "시군구"), ("서울특별시 성동구", "시군구")
        for mine, (org, kind), expected in (
            (["경기도", "부천시"], bucheon, "match"), (["경기도", "부천시"], sungdong, "mismatch"),
            (["경기도", "부천시"], ("경기도 성남시", "시군구"), "mismatch"), (["경기도", ""], bucheon, "unknown"),
            (["경기도", "부천시"], ("경기도", "광역시도"), "match"), (["경기도", ""], ("서울특별시", "광역시도"), "mismatch"),
            (["경기도", "부천시"], ("보건복지부", "중앙행정기관"), "open"),
        ):
            with self.subTest(mine=mine, org=org):
                self.assertEqual(conditions.judge(item(org=org, org_type=kind), state(region=mine)), {"region": expected})

    def test_institution_of_another_city_in_the_same_province_is_not_a_match(self):
        for mine, places, expected in (
            (["서울특별시", "마포구"], ["강동", "서울"], "unknown"), (["서울특별시", "강동구"], ["강동", "서울"], "match"),
            (["서울특별시", ""], ["강동", "서울"], "unknown"), (["서울특별시", "마포구"], ["서울"], "match"),
            (["서울특별시", "강서구"], ["강서", "부산"], "unknown"), (["경기도", "부천시"], ["부천"], "match"),
        ):
            with self.subTest(mine=mine, places=places):
                institution = {**item(org="기관", org_type="지방공기업"), "places": places}
                self.assertEqual(conditions.judge(institution, state(region=mine)), {"region": expected})


class ContradictTests(unittest.TestCase):
    """처음에 한 말이 지금 조건과 어긋나게 됐는가?"""
    BEFORE = dict(region=["경기도", "부천시"], age=[28, 28], income=2, status={"job_seeking": True})

    def test_changing_or_removing_what_was_known(self):
        before = state(**self.BEFORE)
        for change in ({"target": "parent"}, {"region": ["서울특별시", ""]}, {"region": ["경기도", "수원시"]}, {"region": ["경기도", ""]}, {"region": None},
                       {"age": [45, 45]}, {"age": [20, 29]}, {"age": None}, {"income": 3}, {"income": None}, {"status": {}}, {"status": {"job_seeking": False}}):
            with self.subTest(change=change):
                self.assertTrue(conditions.contradicts(before, state(**{**self.BEFORE, **change})))

    def test_changing_family_size_or_earnings(self):
        money = dict(household=2, earnings=250)
        for change in ({"household": 3}, {"household": None}, {"earnings": 260}, {"earnings": None}):
            with self.subTest(change=change):
                self.assertTrue(conditions.contradicts(state(**money), state(**{**money, **change})))
        self.assertFalse(conditions.contradicts(state(earnings=0), state(earnings=0, household=2)))      # 새로 알게 된 것은 괜찮다
        alone = state(status={"single_household": True})
        self.assertEqual([conditions.contradicts(alone, state(household=n)) for n in (1, 2)], [False, True])

    def test_adding_or_narrowing_is_fine(self):
        self.assertFalse(conditions.contradicts(state(), state(**self.BEFORE)))
        self.assertFalse(conditions.contradicts(state(region=["경기도", ""], age=[20, 29]), state(region=["경기도", "부천시"], age=[28, 28])))
        self.assertFalse(conditions.contradicts(state(**self.BEFORE), state(**{**self.BEFORE, "status": {"job_seeking": True, "no_house": True}}, topic="월세")))


class CleanStateTests(unittest.TestCase):
    EMPTY = {"target": "me", "region": None, "age": None, "status": {}, "household": None, "earnings": None, "income": None, "percent": None, "topic": "", "terms": [], "names": [], "need": "",
             "skipped": [], "asked": 0}

    def test_garbage_becomes_empty_state(self):
        for raw in (None, [], "x", 3, {}, {"age": [-5, 999]}, {"age": [40, 20]}, {"age": [True, 3]}, {"age": ["1", "2"]},
                    {"status": {"hack": True, "job_seeking": "yes"}}, {"status": []}, {"region": ["화성", ""]},
                    {"region": "서울"}, {"income": 9}, {"income": True}, {"household": 0}, {"household": 21}, {"household": True}, {"household": "2"}, {"earnings": -1}, {"earnings": "250"}, {"percent": -1}, {"percent": 1001}, {"percent": "60"}, {"target": {}}, {"terms": [1, {}]},
                    {"skipped": [[], "hack"]}, {"asked": -3}, {"topic": 5}):
            with self.subTest(raw=raw):
                self.assertEqual(conditions.clean_state(raw), self.EMPTY)

    def test_scheme_names_are_cleaned(self):
        self.assertEqual(conditions.clean_state({})["names"], [])
        self.assertEqual([conditions.clean_state({"need": n})["need"] for n in (3, None, " 월세 ", "가" * 500)], ["", "", "월세", "가" * conditions.MAX_NEED])
        self.assertEqual(conditions.clean_state({"names": "장제급여"})["names"], [])
        got = conditions.clean_state({"names": ["가" * 30, 3, " 장제급여 ", "나", "다", "라", "마"]})["names"]
        self.assertEqual(got, ["가" * 20, "장제급여", "나", "다", "라"])

    def test_long_text_is_cut(self):
        cleaned = conditions.clean_state({"topic": "가" * 5000, "terms": ["나" * 500] * 9, "region": ["경기도", "다" * 500]})
        self.assertEqual((len(cleaned["topic"]), len(cleaned["terms"]), len(cleaned["terms"][0])), (100, 3, 20))
        self.assertLessEqual(len(cleaned["region"][1]), 20)

    def test_good_values_are_kept(self):
        good = {"target": "parent", "region": ["경기도", "부천시"], "age": [70, 70], "status": {"no_house": False}, "household": 2, "earnings": None, "income": 1, "percent": None,
                "topic": "의료비", "terms": ["진료비"], "names": ["의료급여"], "need": "병원비가 많이 나와요", "skipped": ["work"], "asked": 2}
        self.assertEqual(conditions.clean_state(good), good)

    def income_of(self, **values):
        with mock.patch.object(conditions.income, "today", return_value=date(2026, 12, 23)):
            got = state(**values)
        return got["income"], got["percent"]

    def test_income_is_worked_out_from_family_size_and_earnings(self):
        self.assertEqual(self.income_of(household=2, earnings=250), (2, 60))
        self.assertEqual(self.income_of(household=4, earnings=0), (1, 0))            # 소득이 없는 것은 모르는 것이 아니다
        self.assertEqual(self.income_of(earnings=0), (1, 0))                         # 0원은 가족이 몇 명이든 0%다
        self.assertEqual(self.income_of(status={"single_household": True}, earnings=200), (3, 78))      # 혼자 산다고 했으면 1명이다

    def test_income_waits_for_the_family_size(self):
        self.assertEqual(self.income_of(earnings=250), (None, None))
        self.assertEqual(self.income_of(earnings=250, status={"single_household": False}), (None, None))

    def test_worked_out_income_wins_over_what_the_browser_sent(self):
        self.assertEqual(self.income_of(household=2, earnings=250, income=5, percent=999), (2, 60))
        self.assertEqual(self.income_of(earnings=250, income=5), (None, None))       # 가족 수를 지웠으면 옛 구간도 믿지 않는다
        self.assertEqual(self.income_of(household=2, income=5), (5, None))           # 금액 버튼으로 고른 구간은 그대로 둔다
        self.assertEqual(self.income_of(income=5, percent=80), (3, 80))              # 비율을 말했으면 구간은 비율로 정한다


if __name__ == "__main__":
    unittest.main()
