"""거르기·순위와 다음 질문 고르기 테스트. 작은 혜택 목록을 직접 만들어 쓴다."""
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import conditions  # noqa: E402
import gov  # noqa: E402
import matcher  # noqa: E402
import questions  # noqa: E402

OPEN = ["JA0322", "JA0410"]


def item(name, age=(0, 120), flags=OPEN, org="보건복지부", org_type="중앙행정기관", views=0, cond=True):
    return {"id": name, "name": name, "summary": "", "target": "", "benefit": "", "org": org, "org_type": org_type,
            "views": views, "cond": {"age": list(age) if age else None, "flags": list(flags)} if cond else None}


def local(name, org, **kw):
    return item(name, org=org, org_type="시군구", **kw)


def state(**values):
    return conditions.clean_state(values)


def names(index, st):
    return [index.items[h.idx]["name"] for h in matcher.rank(index, st)]


FILLER = [item(f"문화 체육 {i}") for i in range(30)]      # 흔한 글자가 되지 않게 섞는 무관한 혜택


class RankTests(unittest.TestCase):
    def test_mismatch_is_removed_and_unknown_stays(self):
        index = gov.GovIndex([item("청년 월세 지원", age=(19, 34)), item("노인 월세 지원", age=(65, 120)),
                              item("모름 월세 지원", cond=False), *FILLER])
        self.assertEqual(set(names(index, state(topic="월세", age=[28, 28]))), {"청년 월세 지원", "모름 월세 지원"})

    def test_matching_condition_ranks_higher(self):
        index = gov.GovIndex([item("일반 월세 지원", views=100000), item("구직 월세 지원", flags=["JA0327"]), *FILLER])
        self.assertEqual(names(index, state(topic="월세", status={"job_seeking": True}))[0], "구직 월세 지원")

    def test_known_city_comes_first_and_other_city_is_removed(self):
        index = gov.GovIndex([item("전국 월세 지원"), local("부천 월세 지원", "경기도 부천시"),
                              local("성동 월세 지원", "서울특별시 성동구"), *FILLER])
        self.assertEqual(names(index, state(topic="월세", region=["경기도", "부천시"])), ["부천 월세 지원", "전국 월세 지원"])

    def test_national_comes_first_when_region_is_unknown(self):
        index = gov.GovIndex([local("부천 월세 지원", "경기도 부천시", views=100000), item("전국 월세 지원"), *FILLER])
        self.assertEqual(names(index, state(topic="월세"))[0], "전국 월세 지원")

    def test_unrelated_benefits_are_not_candidates(self):
        index = gov.GovIndex([item("청년 월세 지원", age=(19, 34)), item("청년 문화 카드", age=(19, 34)), *FILLER])
        self.assertEqual(names(index, state(topic="월세", age=[28, 28])), ["청년 월세 지원"])

    def test_empty_topic_lists_only_benefits_with_a_match(self):
        index = gov.GovIndex([item("청년 카드", age=(19, 34)), item("누구나 카드"), item("모름 카드", cond=False)])
        self.assertEqual(names(index, state(age=[28, 28])), ["청년 카드"])
        self.assertEqual(names(index, state()), [])

    def test_ai_terms_count_less_than_users_words(self):
        index = gov.GovIndex([item("실업급여 안내"), item("해고 상담 안내"), *FILLER])
        self.assertEqual(names(index, state(topic="해고 상담", terms=["실업급여"])), ["해고 상담 안내", "실업급여 안내"])

    def test_scheme_name_finds_a_benefit_with_different_letters(self):
        index = gov.GovIndex([item("장제급여"), *FILLER])
        self.assertEqual(names(index, state(topic="장례비")), [])
        self.assertEqual(names(index, state(topic="장례비", names=["장제급여"])), ["장제급여"])

    def test_regional_institution_is_not_treated_as_national(self):
        index = gov.GovIndex([item("월세 지원 도립", org="경기도의료원", org_type="지방출자_출연기관", views=200000), item("월세 지원 전국"),
                              local("부천 카드", "경기도 부천시"), *FILLER])
        self.assertEqual(names(index, state(topic="월세"))[0], "월세 지원 전국")
        self.assertEqual(names(index, state(topic="월세", region=["경기도", ""]))[0], "월세 지원 도립")
        busan = state(topic="월세", region=["부산광역시", ""])
        self.assertEqual(names(index, busan), ["월세 지원 전국", "월세 지원 도립"])       # 이름만으로는 확실하지 않아 빼지 않는다
        self.assertEqual(matcher.rank(index, busan)[1].judged["region"], "unknown")

    def test_national_bodies_are_not_mistaken_for_a_region(self):
        index = gov.GovIndex([local("축제", "경상남도 산청군"), item("문화재 관람", org="국가유산청"), item("진료", org="서울대학교병원", org_type="공공기관"),
                              item("문화 강좌", org="산청문화재단", org_type="지방출자_출연기관")])
        self.assertEqual([i["places"] for i in index.items], [[], [], [], ["산청"]])

    def test_district_with_a_one_letter_name_is_found_in_an_institution(self):
        index = gov.GovIndex([local("축제", "서울특별시 중구"), local("행사", "서울특별시 성동구"),
                              item("체육시설", org="서울특별시중구시설관리공단", org_type="지방공기업"), item("주차장", org="성동구도시관리공단", org_type="지방공기업")])
        self.assertEqual([i["places"] for i in index.items[2:]], [["서울", "중구"], ["성동구"]])

    def test_wide_age_range_counts_less_than_a_targeted_one(self):
        index = gov.GovIndex([item("월세 지원 가", age=(18, 120), views=100000), item("월세 지원 나", age=(19, 34)), *FILLER])
        self.assertEqual(names(index, state(topic="월세", age=[28, 28])), ["월세 지원 나", "월세 지원 가"])

    def test_benefit_for_an_unmentioned_group_goes_down(self):
        index = gov.GovIndex([item("월세 지원 장애", flags=["JA0328"], views=200000), item("월세 지원 일반"), *FILLER])
        self.assertEqual(names(index, state(topic="월세")), ["월세 지원 일반", "월세 지원 장애"])
        self.assertEqual(names(index, state(topic="월세", status={"disabled": True}))[0], "월세 지원 장애")

    def test_common_conditions_are_not_pushed_down(self):
        index = gov.GovIndex([item("월세 지원 무주택", flags=["JA0412"], views=200000), item("월세 지원 일반"), *FILLER])
        self.assertEqual(names(index, state(topic="월세"))[0], "월세 지원 무주택")


class DuplicateTests(unittest.TestCase):
    def load(self, gov24, bokjiro):
        with tempfile.TemporaryDirectory() as folder:
            paths = Path(folder) / "g.json", Path(folder) / "b.json"
            for path, items in zip(paths, (gov24, bokjiro)):
                path.write_text(json.dumps({"collected_at": "2026-12-22", "items": items}), encoding="utf-8")
            with mock.patch.object(gov, "DATA_PATH", paths[0]), mock.patch.object(gov, "BOKJIRO_PATH", paths[1]):
                return [it["name"] for it in gov.load_index().items]

    def test_same_benefit_in_both_sources_is_kept_once(self):
        self.assertEqual(self.load([item("청년월세 지원", org="국토교통부")],
                                   [item("청년월세 지원사업", org="국토교통부 청년주거정책과")]), ["청년월세 지원"])

    def test_same_benefit_with_another_ending_is_kept_once(self):
        for gov24, bokjiro in (("장수수당", "장수수당 지급"), ("출산지원금 지원", "출산지원금 지급"), ("생계급여", "생계급여(맞춤형 급여)"), ("밑반찬 배달 지원", "밑반찬 배달사업")):
            with self.subTest(bokjiro=bokjiro):
                self.assertEqual(self.load([local(gov24, "경기도 화성시")], [local(bokjiro, "경기도 화성시")]), [gov24])
        self.assertEqual(self.load([local("장수수당", "경기도 화성시")], [local("장수수당 지급", "경기도 수원시")]), ["장수수당", "장수수당 지급"])      # 다른 지역이면 다른 혜택이다
        self.assertEqual(self.load([item("의료급여 (요양비)", org="보건복지부")], [item("의료급여 (장애인보조기기)", org="보건복지부 기초의료보장과")]), ["의료급여 (요양비)", "의료급여 (장애인보조기기)"])

    def test_different_benefits_are_kept(self):
        kept = self.load([item("조손가정 학습 지원"), item("조손가정 학습지원사업", age=(0, 12)), local("월세 지원", "경기도 부천시")],
                         [local("월세 지원", "경기도 성남시")])
        self.assertEqual(len(kept), 4)


class QuestionTests(unittest.TestCase):
    def ages(self, word="월세"):
        return [item(f"{word} 지원 {low} {i}", age=(low, high)) for low, high in ((0, 19), (20, 39), (40, 64), (65, 120))
                for i in range(6)]

    def test_empty_topic_is_asked_first(self):
        index = gov.GovIndex(self.ages())
        q = questions.choose(index, state(age=[28, 28]))
        self.assertEqual(q.field, "topic")
        self.assertTrue(all(option["set"]["topic"] for option in q.options))

    def test_picks_the_question_that_changes_results_most(self):
        q = questions.choose(gov.GovIndex(self.ages() + FILLER), state(topic="월세"))
        self.assertEqual(q.field, "age")
        self.assertGreaterEqual(q.change, 2)
        self.assertEqual(q.candidates, 24)

    def test_status_question_can_win_over_region_and_age(self):
        items = [item(f"월세 지원 {i}", views=1000 - i) for i in range(12)]
        items += [item(f"월세 지원 구직 {i}", flags=["JA0327"]) for i in range(10)]
        items += [item(f"월세 지원 직장 {i}", flags=["JA0326"]) for i in range(10)]
        q = questions.choose(gov.GovIndex(items + FILLER), state(topic="월세"))
        self.assertEqual(q.field, "work")

    def test_topic_buttons_also_search_each_word(self):
        index = gov.GovIndex([item("육아휴직 급여"), item("출산 축하금"), item("임신 검진 지원"), *FILLER])
        birth = next(o for o in questions.OPTIONS["topic"] if "출산" in o["label"])
        self.assertEqual(set(names(index, questions.apply(state(), birth["set"]))), {"육아휴직 급여", "출산 축하금", "임신 검진 지원"})

    def test_never_repeats_skipped_or_known(self):
        index = gov.GovIndex(self.ages() + FILLER)
        self.assertIsNone(questions.choose(index, state(topic="월세", skipped=["age"])))
        known = questions.choose(index, state(topic="월세", age=[20, 60]))
        self.assertTrue(known is None or known.field != "age")

    def test_never_asks_income_or_sensitive(self):
        items = [item(f"월세 지원 {code} {i}", flags=[code]) for code in ("JA0201", "JA0205", "JA0328", "JA0329", "JA0403")
                 for i in range(6)]
        q = questions.choose(gov.GovIndex(items + FILLER), state(topic="월세"))
        self.assertIsNone(q)

    def test_asks_the_family_size_only_after_hearing_what_one_earns(self):
        index = gov.GovIndex(self.ages() + FILLER)
        q = questions.choose(index, state(topic="월세", earnings=250))
        self.assertEqual((q.field, [o["label"] for o in q.options][:2], q.options[1]["set"]), ("household", ["1명", "2명"], {"household": 2}))
        for known in ({"household": 2}, {"status": {"single_household": True}}, {"skipped": ["household"]}):
            with self.subTest(known=known):
                self.assertEqual(questions.choose(index, state(topic="월세", earnings=250, **known)).field, "age")
        self.assertEqual(questions.choose(index, state(earnings=250)).field, "topic")      # 무엇을 찾는지가 먼저다
        self.assertEqual(questions.choose(index, state(topic="월세", earnings=0)).field, "age")      # 소득이 없으면 가족 수와 상관없다

    def test_asks_the_family_size_even_when_few_benefits_are_left(self):
        """소득을 말했는데 아무 반응이 없으면 못 알아들은 것처럼 보인다"""
        self.assertEqual(questions.choose(gov.GovIndex(self.ages()[4:8] + FILLER), state(topic="월세", earnings=250)).field, "household")

    def test_asks_the_family_size_even_after_three_questions(self):
        """세 번째 질문에 답하면서 소득을 말한 사람"""
        index = gov.GovIndex(self.ages() + FILLER)
        self.assertEqual(questions.choose(index, state(topic="월세", earnings=250, asked=3)).field, "household")
        self.assertIsNone(questions.choose(index, state(topic="월세", earnings=250, asked=3, skipped=["household"])))

    def test_asks_what_one_earns_last_and_only_when_the_family_size_was_said(self):
        index = gov.GovIndex(self.ages() + FILLER)
        self.assertEqual(questions.choose(index, state(topic="월세", household=2)).field, "age")
        with mock.patch.object(conditions.income, "today", return_value=date(2026, 12, 23)):
            q = questions.choose(index, state(topic="월세", household=2, skipped=["age"]))
        self.assertEqual((q.field, [o["label"] for o in q.options]), ("earnings", ["200만원까지", "310만원까지", "410만원까지", "830만원까지", "830만원 넘게"]))
        self.assertEqual([o["set"] for o in q.options], [{"income": n} for n in range(1, 6)])
        for known in ({"earnings": 0}, {"income": 3}, {"skipped": ["age", "earnings"]}):
            with self.subTest(known=known):
                self.assertIsNone(questions.choose(index, state(**{"topic": "월세", "household": 2, "skipped": ["age"], **known})))
        with mock.patch.object(conditions.income, "today", return_value=date(2026, 12, 23)):
            alone = questions.choose(index, state(topic="월세", skipped=["age"], status={"single_household": True}))
        self.assertEqual((alone.field, alone.options[0]["label"]), ("earnings", "120만원까지"))      # AI가 어느 칸에 적었든 혼자 산다는 말은 가족 수를 말한 것이다
        self.assertIsNone(questions.choose(index, state(topic="월세", skipped=["age"])))             # 아무 말도 하지 않은 사람에게는 묻지 않는다

    def test_never_asks_whether_one_lives_alone_after_the_family_size(self):
        items = [item(f"월세 지원 {i}", flags=["JA0404"]) for i in range(12)] + [item(f"월세 보탬 {i}") for i in range(12)]
        index = gov.GovIndex(items + FILLER)
        self.assertEqual(questions.choose(index, state(topic="월세")).field, "single_household")
        self.assertNotEqual(getattr(questions.choose(index, state(topic="월세", household=3)), "field", None), "single_household")

    def test_stops_after_three_in_a_row(self):
        index = gov.GovIndex(self.ages() + FILLER)
        self.assertIsNotNone(questions.choose(index, state(topic="월세", asked=2)))
        self.assertIsNone(questions.choose(index, state(topic="월세", asked=3)))

    def test_stops_when_few_candidates_or_little_change(self):
        self.assertIsNone(questions.choose(gov.GovIndex(self.ages()[4:8] + FILLER), state(topic="월세")))
        same = [item(f"월세 지원 {i}") for i in range(20)]
        self.assertIsNone(questions.choose(gov.GovIndex(same + FILLER), state(topic="월세")))

    def test_a_child_is_not_asked_about_pregnancy(self):
        items = [item(f"출산 지원 {code} {i}", flags=[code]) for code in ("JA0302", "JA0303") for i in range(10)]
        q = questions.choose(gov.GovIndex(items + FILLER), state(topic="출산", life="birth", target="child"))
        self.assertNotEqual(getattr(q, "field", None), "birth")

    def test_birth_question_only_when_relevant(self):
        items = [item(f"{word} 지원 {code} {i}", flags=[code]) for word in ("출산", "월세") for code in ("JA0302", "JA0303")
                 for i in range(10)]
        index = gov.GovIndex(items + FILLER)
        self.assertEqual(questions.choose(index, state(topic="출산", life="birth")).field, "birth")
        self.assertIsNone(questions.choose(index, state(topic="월세")))

    def test_every_option_is_a_valid_state_change(self):
        for field, options in questions.OPTIONS.items():
            for option in options:
                with self.subTest(field=field, option=option["label"]):
                    changed = questions.apply(state(), option["set"])
                    self.assertEqual(conditions.clean_state(changed), changed)
                    self.assertNotEqual(changed, state())


if __name__ == "__main__":
    unittest.main()
