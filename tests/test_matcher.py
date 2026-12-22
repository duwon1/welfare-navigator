"""거르기·순위와 다음 질문 고르기 테스트. 작은 혜택 목록을 직접 만들어 쓴다."""
import sys
import unittest
from pathlib import Path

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

    def test_stops_after_three_in_a_row(self):
        index = gov.GovIndex(self.ages() + FILLER)
        self.assertIsNotNone(questions.choose(index, state(topic="월세", asked=2)))
        self.assertIsNone(questions.choose(index, state(topic="월세", asked=3)))

    def test_stops_when_few_candidates_or_little_change(self):
        self.assertIsNone(questions.choose(gov.GovIndex(self.ages()[4:8] + FILLER), state(topic="월세")))
        same = [item(f"월세 지원 {i}") for i in range(20)]
        self.assertIsNone(questions.choose(gov.GovIndex(same + FILLER), state(topic="월세")))

    def test_birth_question_only_when_relevant(self):
        items = [item(f"{word} 지원 {code} {i}", flags=[code]) for word in ("출산", "월세") for code in ("JA0302", "JA0303")
                 for i in range(10)]
        index = gov.GovIndex(items + FILLER)
        self.assertEqual(questions.choose(index, state(topic="출산")).field, "birth")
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
