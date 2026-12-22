"""조건 검사와 혜택 비교 테스트."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import conditions  # noqa: E402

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

    def test_adding_or_narrowing_is_fine(self):
        self.assertFalse(conditions.contradicts(state(), state(**self.BEFORE)))
        self.assertFalse(conditions.contradicts(state(region=["경기도", ""], age=[20, 29]), state(region=["경기도", "부천시"], age=[28, 28])))
        self.assertFalse(conditions.contradicts(state(**self.BEFORE), state(**{**self.BEFORE, "status": {"job_seeking": True, "no_house": True}}, topic="월세")))


class CleanStateTests(unittest.TestCase):
    EMPTY = {"target": "me", "region": None, "age": None, "status": {}, "income": None, "topic": "", "terms": [], "names": [], "need": "",
             "skipped": [], "asked": 0}

    def test_garbage_becomes_empty_state(self):
        for raw in (None, [], "x", 3, {}, {"age": [-5, 999]}, {"age": [40, 20]}, {"age": [True, 3]}, {"age": ["1", "2"]},
                    {"status": {"hack": True, "job_seeking": "yes"}}, {"status": []}, {"region": ["화성", ""]},
                    {"region": "서울"}, {"income": 9}, {"income": True}, {"target": {}}, {"terms": [1, {}]},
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
        good = {"target": "parent", "region": ["경기도", "부천시"], "age": [70, 70], "status": {"no_house": False}, "income": 1,
                "topic": "의료비", "terms": ["진료비"], "names": ["의료급여"], "need": "병원비가 많이 나와요", "skipped": ["work"], "asked": 2}
        self.assertEqual(conditions.clean_state(good), good)


if __name__ == "__main__":
    unittest.main()
