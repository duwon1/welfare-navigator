"""말을 조건으로 바꾸는 테스트. AI 응답은 가짜 JSON을 쓴다."""
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import conditions  # noqa: E402
import gov  # noqa: E402
import llm  # noqa: E402
import understand  # noqa: E402

ORGS = ("경기도 부천시", "경기도 성남시", "서울특별시 성동구", "서울특별시 중구", "부산광역시 중구", "인천광역시 부평구")
INDEX = gov.GovIndex([{"name": f"월세 지원 {i}", "summary": "실업급여", "target": "", "benefit": "", "org": org,
                       "org_type": "시군구", "views": 0} for i, org in enumerate(ORGS)])
BUCHEON = ["경기도", "부천시"]


def state(**values):
    return conditions.clean_state(values)


def fact(field, value, quote):
    return {"field": field, "value": value, "quote": quote}


def place(sido, sigungu, quote):
    return fact("region", {"sido": sido, "sigungu": sigungu}, quote)


def money(*amounts):
    return [{"amount": amount, "per": per} for amount, per in amounts]


class ParseTests(unittest.TestCase):
    def parse(self, message, reply, before=None, asked=None, shown=False):
        self.sent, self.options = [], {}
        if isinstance(reply, dict):                       # set=[...] 은 조건 이름을 칸으로 옮긴 답이 된다
            reply = {**reply, **{f["field"]: {k: f[k] for k in ("value", "quote") if k in f} for f in reply.pop("set", []) if isinstance(f, dict)}}

        def chat(messages, **kwargs):
            self.sent.append(messages)
            self.options = kwargs
            if isinstance(reply, Exception):
                raise reply
            return (reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)), 70, "fake"
        return understand.parse(INDEX, message, before or state(), asked, chat, shown)

    def test_conditions_are_read(self):
        update = self.parse("부천 사는 28살인데 월세가 부담돼요", {
            "set": [place("경기", "부천시", "부천 사는"), fact("age", [28, 28], "28살")], "topic": "월세", "terms": ["임차료"],
            "intent": "search"})
        self.assertEqual(update.state, state(region=BUCHEON, age=[28, 28], topic="월세", terms=["임차료"], need="부천 사는 28살인데 월세가 부담돼요"))
        self.assertEqual((update.intent, update.dropped, update.tokens), ("search", [], 70))

    def test_condition_without_quote_in_message_is_dropped(self):
        update = self.parse("월세가 부담돼요", {"set": [fact("no_house", True, "집이 없어요"), fact("age", [28, 28], ""),
                                                  {"field": "job_seeking", "value": True}], "topic": "월세"})
        self.assertEqual(update.state, state(topic="월세", need="월세가 부담돼요"))
        self.assertCountEqual(update.dropped, ["no_house", "age", "job_seeking"])

    def test_unknown_field_or_value_is_dropped(self):
        update = self.parse("28살 화성 살아요", {"set": [fact("hack", True, "28살"), fact("age", [28, 999], "28살"),
                                                     place("모름", "안드로메다", "화성"), fact("employee", "yes", "살아요"), "x", None]})
        self.assertEqual(update.state, state())

    def test_correction_replaces_old_value(self):
        update = self.parse("28살 아니고 38살이에요", {"set": [fact("age", [38, 38], "38살")]}, state(age=[28, 28], topic="월세"))
        self.assertEqual(update.state, state(age=[38, 38], topic="월세"))

    def test_condition_can_be_removed(self):
        update = self.parse("나이는 빼고 찾아줘", {"remove": ["age", "hack"]}, state(region=BUCHEON, age=[28, 28], status={"employee": True}))
        self.assertEqual(update.state, state(region=BUCHEON, status={"employee": True}))
        update = self.parse("직장 얘기는 빼줘", {"remove": ["employee"]}, state(status={"employee": True}))
        self.assertEqual(update.state, state())

    def test_changing_target_clears_personal_conditions(self):
        before = state(region=BUCHEON, age=[30, 30], income=2, status={"employee": True}, topic="의료비", skipped=["birth"], asked=2)
        update = self.parse("어머니 걸로 찾아주세요. 68세세요", {"target": {"value": "parent", "quote": "어머니"},
                                                     "set": [fact("age", [68, 68], "68세")]}, before)
        self.assertEqual(update.state, state(target="parent", region=BUCHEON, age=[68, 68], topic="의료비"))

    def test_target_needs_a_quote_too(self):
        self.assertEqual(self.parse("월세 지원", {"target": {"value": "parent", "quote": "어머니"}}).state["target"], "me")

    def test_short_answer_uses_the_pending_question(self):
        self.assertEqual(self.parse("28", {"set": [fact("age", [28, 28], "28")]}, asked="age").state["age"], [28, 28])
        self.assertIn("age", str(self.sent))

    def test_earnings_are_added_up_by_code(self):
        said = "저 200, 남편 300 벌고 연봉은 3600이에요"
        for amounts, expected in (([(250, "month")], 250), ([(200, "month"), (300, "month")], 500), ([(3600, "year")], 300), ([(200, "month"), (6000, "year")], 700), ([(0, "month")], 0),
                                  ([], None), ([(-5, "month")], None), ([("250", "month")], None), ([(250, "week")], None), ([(99999, "month"), (99999, "month")], None)):
            with self.subTest(amounts=amounts):
                update = self.parse(said, {"set": [fact("earnings", money(*amounts), said)]})
                self.assertEqual((update.state["earnings"], update.dropped), (expected, [] if expected is not None else ["earnings"]))
        for broken in (250, {"amount": 250, "per": "month"}, [250], None):
            self.assertIsNone(self.parse(said, {"set": [fact("earnings", broken, said)]}).state["earnings"])

    def test_earnings_need_words_from_the_message(self):
        update = self.parse("월세가 50만원이에요", {"topic": "월세", "set": [fact("earnings", money((250, "month")), "월 250 벌어요")]})
        self.assertEqual((update.state["earnings"], update.dropped), (None, ["earnings"]))

    def test_family_size_and_earnings_in_one_message(self):
        update = self.parse("엄마랑 둘이 살고 한 달에 250 정도 벌어요", {"set": [
            fact("household", 2, "엄마랑 둘이 살고"), fact("earnings", money((250, "month")), "한 달에 250"), fact("income", 5, "250")]})
        self.assertEqual((update.state["household"], update.state["earnings"], update.state["income"]), (2, 250, 2))      # AI가 짐작한 구간보다 계산이 이긴다

    def test_new_family_size_drops_what_was_chosen_for_the_old_one(self):
        chosen = state(household=2, income=3)              # 2명일 때의 금액 버튼으로 고른 구간
        update = self.parse("아 셋이 살아요", {"set": [fact("household", 3, "셋이")]}, chosen)
        self.assertEqual(update.state, state(household=3))
        self.assertEqual(self.parse("둘이 사는데 또 있나요", {"set": [fact("household", 2, "둘이")]}, chosen).state, chosen)      # 같은 말을 또 한 것이다
        update = self.parse("동생도 들어와서 둘이 살아요", {"set": [fact("household", 2, "둘이")]}, state(status={"single_household": True}, earnings=200))
        self.assertEqual(update.state, state(household=2, earnings=200))

    def test_saying_one_lives_alone_replaces_the_family_size(self):
        update = self.parse("이제 혼자 살아요", {"set": [fact("single_household", True, "혼자 살아요")]}, state(household=3, earnings=200))
        self.assertEqual(update.state, state(status={"single_household": True}, earnings=200))
        same = self.parse("네 식구랑 살아요", {"set": [fact("single_household", False, "식구랑 살아요")]}, state(household=4))
        self.assertEqual(same.state["household"], 4)

    def test_a_ratio_said_directly_replaces_the_amount(self):
        update = self.parse("중위소득 80%래요", {"set": [fact("income", 80, "중위소득 80%")]}, state(household=2, earnings=250))
        self.assertEqual(update.state, state(household=2, percent=80))

    def test_the_bracket_of_a_ratio_is_decided_by_code(self):
        for said, expected in ((50, 1), (51, 2), (80, 3), (100, 3), (180, 4), (250, 5), (0, 1)):
            with self.subTest(said=said):
                got = self.parse("중위소득 비율이요", {"set": [fact("income", said, "중위소득 비율")]}).state
                self.assertEqual((got["income"], got["percent"]), (expected, said))
        for broken in (-1, 1001, "80", True, None):
            self.assertIsNone(self.parse("중위소득 비율이요", {"set": [fact("income", broken, "중위소득 비율")]}).state["income"])

    def test_a_ratio_survives_hearing_the_family_size_for_the_first_time(self):
        update = self.parse("둘이 사는데 중위소득 80%래요", {"set": [fact("household", 2, "둘이"), fact("income", 80, "중위소득 80%")]})
        self.assertEqual(update.state, state(household=2, percent=80))
        self.assertEqual(self.parse("둘이 살아요", {"set": [fact("household", 2, "둘이")]}, state(income=3)).state, state(household=2, income=3))
        alone = state(status={"single_household": True}, income=3)      # 1명의 금액 버튼으로 고른 구간이다
        self.assertEqual(self.parse("이제 둘이 살아요", {"set": [fact("household", 2, "둘이")]}, alone).state, state(household=2))

    def test_a_ratio_is_kept_when_the_amount_said_with_it_cannot_be_used(self):
        both = {"set": [fact("income", 80, "중위소득 80%"), fact("earnings", money((250, "month")), "월 250")]}
        self.assertEqual(self.parse("월 250이고 중위소득 80%래요", dict(both)).state, state(percent=80))
        self.assertEqual(self.parse("월 250이고 중위소득 80%래요", dict(both), state(household=2)).state, state(household=2, earnings=250))

    def test_a_ratio_said_directly_outlives_the_family_size(self):
        """비율은 말한 것이고, 금액 버튼으로 고른 구간은 가족 수에 맞춘 것이다"""
        self.assertEqual(understand.without(state(household=2, percent=60), "household"), state(percent=60))
        self.assertEqual(self.parse("아니 모두 넷이에요", {"set": [fact("household", 4, "넷")]}, state(household=2, percent=60)).state, state(household=4, percent=60))
        self.assertEqual(understand.without(state(status={"single_household": True}, income=2), "single_household"), state())      # 1명의 금액으로 고른 구간
        self.assertEqual(understand.without(state(status={"single_household": True}, percent=60), "single_household"), state(percent=60))

    def test_removing_income_leaves_nothing_behind(self):
        known = state(household=2, earnings=250, topic="월세")
        for name in ("earnings", "income"):
            self.assertEqual(understand.without(known, name), state(household=2, topic="월세"), name)
        self.assertEqual(understand.without(known, "household"), state(earnings=250, topic="월세"))
        self.assertEqual(understand.without(state(household=2, income=3), "household"), state())

    def test_terms_are_limited_to_three_and_go_with_the_topic(self):
        update = self.parse("회사에서 잘렸어요", {"topic": "해고", "terms": ["실직", "실업급여", "구직급여", "퇴직"]}, state(topic="월세", terms=["전세"]))
        self.assertEqual((update.state["topic"], update.state["terms"]), ("해고", ["실직", "실업급여", "구직급여"]))
        kept = self.parse("28살이요", {"set": [fact("age", [28, 28], "28살")], "topic": None, "terms": ["엉뚱"]}, state(topic="월세", terms=["전세"]))
        self.assertEqual((kept.state["topic"], kept.state["terms"]), ("월세", ["전세"]))

    def test_other_counts_only_when_nothing_was_said(self):
        self.assertEqual(self.parse("안녕하세요", {"intent": "other"}).intent, "other")
        update = self.parse("아니요", {"intent": "other", "set": [fact("no_house", False, "아니요")]}, asked="no_house")
        self.assertEqual((update.intent, update.state["status"]), ("search", {"no_house": False}))

    def test_answer_to_the_question_needs_no_quote(self):
        self.assertEqual(self.parse("28", {"set": [fact("age", {"said": "나이", "low": 28, "high": 28}, "28살")]}, asked="age").state["age"], [28, 28])
        self.assertEqual(self.parse("28", {"set": [fact("employee", True, "회사원")]}, asked="age").state["status"], {})

    def test_every_condition_has_a_slot_in_the_schema(self):
        self.parse("안녕", {"intent": "other"})
        schema = self.options["schema"]
        self.assertTrue(set(conditions.STATUS) | {"target", "region", "age", "household", "earnings", "income", "topic", "topic_from", "need", "life", "terms", "remove", "intent"} <= set(schema["properties"]))
        self.assertEqual(set(schema["required"]), set(schema["properties"]))
        self.assertIs(schema["additionalProperties"], False)

    def test_broken_reply_changes_nothing(self):
        before = state(topic="월세")
        for reply in ("그냥 말", "{깨진", "[1]"):
            with self.subTest(reply=reply):
                update = self.parse("부천 28살", reply, before)
                self.assertEqual((update.state, update.intent), (before, "unclear"))

    def test_scheme_names_follow_the_topic(self):
        new = self.parse("장례 치를 돈이 없어요", {"topic": "장례비", "terms": [], "names": ["장제급여"]}).state
        self.assertEqual(new["names"], ["장제급여"])
        kept = self.parse("저는 40살이에요", {"topic": None, "names": ["엉뚱한 제도"]}, before=new).state
        self.assertEqual((kept["names"], kept["topic"]), (["장제급여"], "장례비"))
        self.assertEqual(self.parse("어머니 거요", {"target": {"value": "parent", "quote": "어머니"}}, before=new).state["names"], ["장제급여"])

    def test_the_need_is_one_sentence_written_by_the_ai(self):
        said = "부천 사는 28살인데 월세가 50만원이라 부담돼요"
        first = self.parse(said, {"topic": "월세", "need": "월세가 50만원이라 부담스럽다"}).state
        self.assertEqual(first["need"], "월세가 50만원이라 부담스럽다")
        more = self.parse("이번 달부터 실직해서요", {"topic": None, "need": "실직해서 월세 50만원이 부담스럽다"}, first).state
        self.assertEqual((more["topic"], more["need"]), ("월세", "실직해서 월세 50만원이 부담스럽다"))
        self.assertEqual(self.parse("서울로 이사했어요", {"topic": None, "set": [place("서울", "", "서울")]}, more).state["need"], more["need"])      # 조건은 들어 있지 않아 그대로 쓴다
        for wrong in ("월세가 70만원이라 부담스럽다", None, 5, ""):      # 지어낸 숫자가 있거나 비었으면 한 말을 그대로 쓴다
            with self.subTest(wrong=wrong):
                self.assertEqual(self.parse(said, {"topic": "월세", "need": wrong}).state["need"], said)
        self.assertEqual(self.parse("안녕하세요", {"topic": None, "need": "인사했다"}).state["need"], "")      # 찾는 것이 없으면 까닭도 없다

    def test_a_topic_that_came_from_a_situation_goes_with_it(self):
        pregnant = self.parse("임신 중이에요", {"set": [fact("pregnant", True, "임신 중")], "topic": "임신 지원", "topic_from": "pregnant", "life": "birth"}).state
        self.assertEqual((pregnant["topic"], pregnant["topic_from"], pregnant["life"]), ("임신 지원", "pregnant", "birth"))
        gone = self.parse("임신은 아니에요", {"set": [fact("pregnant", False, "아니에요")], "topic": None}, pregnant).state
        self.assertEqual((gone["topic"], gone["need"], gone["life"], gone["topic_from"]), ("", "", "", ""))
        self.assertEqual(understand.without(pregnant, "pregnant")["topic"], "")
        said = {**pregnant, "topic_from": ""}              # 따로 말한 주제는 둔다
        self.assertEqual(understand.without(said, "pregnant")["topic"], "임신 지원")
        unheard = self.parse("월세요", {"topic": "월세", "topic_from": "pregnant"}).state
        self.assertEqual(unheard["topic_from"], "")        # 그 상황을 듣지 못했으면 상황에서 나온 주제가 아니다

    def test_what_is_looked_for_can_be_taken_back(self):
        before = state(topic="월세", terms=["전세"], need="월세가 부담된다", age=[28, 28])
        update = self.parse("월세는 이제 됐어요", {"topic": None, "remove": ["topic"]}, before)
        self.assertEqual((update.state, update.removed), (state(age=[28, 28]), ["topic"]))

    def test_a_topic_from_living_alone_stays_when_the_family_size_is_heard(self):
        """가족 수를 알면 '혼자 산다'는 조건은 가족 수 1명으로 바뀐다. 거둔 것이 아니다"""
        alone = self.parse("혼자 살아서 힘들어요", {"topic": "1인가구 지원", "topic_from": "single_household", "set": [fact("single_household", True, "혼자"), fact("household", 1, "혼자")]}).state
        self.assertEqual((alone["topic"], alone["household"]), ("1인가구 지원", 1))
        later = self.parse("부천이요", {"topic": None, "set": [place("경기", "부천시", "부천")]}, alone).state
        self.assertEqual(later["topic"], "1인가구 지원")
        self.assertEqual(understand.without(later, "household")["topic"], "")
        self.assertEqual(self.parse("이제 셋이 살아요", {"topic": None, "set": [fact("household", 3, "셋이")]}, later).state["topic"], "")

    def test_a_topic_from_my_situation_does_not_follow_to_another_person(self):
        mine = state(topic="임신 지원", topic_from="pregnant", life="birth", status={"pregnant": True}, region=BUCHEON)
        got = self.parse("이제 아버지 거요", {"topic": None, "target": {"value": "parent", "quote": "아버지"}}, mine).state
        self.assertEqual(got, state(target="parent", region=BUCHEON))

    def test_asking_about_a_card_for_someone_else_changes_nothing(self):
        """"엄마도 이거 받을 수 있어요?"는 엄마의 혜택을 새로 찾는 말이 아니고, 그 나이는 내 나이가 아니다"""
        mine = state(topic="월세", age=[28, 28])
        update = self.parse("엄마 62살인데 이거 돼요?", {"intent": "detail", "target": {"value": "parent", "quote": "엄마"}, "set": [fact("age", [62, 62], "62살")]}, mine, shown=True)
        self.assertEqual((update.state, update.intent), (mine, "detail"))

    def test_a_child_story_is_heard_even_without_a_new_topic(self):
        self.assertEqual(self.parse("고등학생 딸이에요", {"topic": None, "life": "child"}, state(topic="교육비")).state["life"], "child")

    def test_whose_life_the_help_is_about(self):
        for life, expected in (("birth", "birth"), ("child", "child"), ("none", ""), ("고양이", ""), (None, "")):
            with self.subTest(life=life):
                self.assertEqual(self.parse("교복비가 비싸요", {"topic": "교복비", "life": life}).state["life"], expected)
        self.assertEqual(self.parse("28살이요", {"topic": None, "life": "none"}, state(topic="교복비", life="child")).state["life"], "child")      # 찾는 것이 그대로면 그대로다

    def test_region_must_be_on_the_list(self):
        """어느 시·군·구인지는 AI가 적고, 코드는 목록에 있는지만 본다. 시·도를 모르면 짐작하지 않고 되묻는다"""
        for sido, sigungu, expected in (("경기", "부천시", BUCHEON), ("부산", "중구", ["부산광역시", "중구"]), ("서울", "", ["서울특별시", ""]),
                                        ("모름", "중구", None), ("화성", "", None), ("서울", None, None), ("모름", "", None)):
            with self.subTest(sido=sido, sigungu=sigungu):
                update = self.parse("거기 살아요", {"set": [place(sido, sigungu, "거기")]})
                self.assertEqual((update.state["region"], update.place), (expected, "" if expected else sigungu or ""))
        for broken in ("서울", None, 5, [], {"sido": ["서울"], "sigungu": ["중구"]}):
            self.assertIsNone(self.parse("거기 살아요", {"set": [fact("region", broken, "거기")]}).state["region"])

    def test_a_known_province_is_kept_when_the_city_is_not_on_the_list(self):
        for sido, sigungu, expected in (("경기", "분당구", ["경기도", ""]), ("부산", "부천시", ["부산광역시", ""])):
            update = self.parse("거기 살아요", {"set": [place(sido, sigungu, "거기")]})
            self.assertEqual((update.state["region"], update.place), (expected, sigungu))

    def test_the_ai_is_given_the_names_on_the_list(self):
        self.parse("안녕하세요", {"intent": "other"})
        self.assertIn("경기: 부천시 성남시", str(self.sent))

    def test_age_from_the_birth_year_is_worked_out_by_code(self):
        """AI는 말한 숫자를 그대로 적고, 그것이 나이인지 태어난 해인지만 고른다. 나이는 코드가 센다"""
        with mock.patch.object(understand.income, "today", return_value=date(2026, 12, 24)):
            for said, low, high, expected in (("태어난 해", 1985, 1985, [40, 41]), ("태어난 해", 1990, 1999, [26, 36]), ("태어난 해", 2026, 2026, [0, 0]), ("나이", 28, 28, [28, 28]), ("나이", 50, 59, [50, 59]), ("나이", 0, 0, [0, 0]),
                                              ("태어난 해", 39, 39, None), ("태어난 해", 1800, 1800, None), ("태어난 해", 2030, 2030, None), ("태어난 해", None, 1985, None), ("나이", None, None, None), (None, 28, 28, None)):
                with self.subTest(said=said, low=low, high=high):
                    self.assertEqual(self.parse("그래요", {"set": [fact("age", {"said": said, "low": low, "high": high}, "그래요")]}).state["age"], expected)

    def test_a_question_about_the_cards_keeps_what_was_said_with_it(self):
        before = state(topic="월세")
        update = self.parse("저 62살인데 이거 어디서 신청해요?", {"intent": "detail", "topic": "신청", "set": [fact("age", [62, 62], "62살")]}, before, shown=True)
        self.assertEqual((update.state, update.intent), (state(topic="월세", age=[62, 62]), "detail"))      # 신청을 새로 찾는 것은 아니다

    def test_detail_without_cards_is_a_search(self):
        update = self.parse("국가유공자인데 틀니 지원이 궁금해요", {"intent": "detail", "topic": "틀니", "set": [fact("veteran", True, "국가유공자")]})
        self.assertEqual((update.intent, update.state["topic"], update.state["status"]), ("search", "틀니", {"veteran": True}))

    def test_asking_for_more_needs_cards_and_nothing_new(self):
        before = state(topic="월세", need="월세가 부담된다")
        more = {"intent": "more", "topic": None, "need": "월세 말고 더 보고 싶다"}
        self.assertEqual((self.parse("이거 말고는요?", more, before, shown=True).intent, self.parse("이거 말고는요?", more, before, shown=True).state), ("more", before))
        self.assertEqual(self.parse("이거 말고는요?", more, before).intent, "search")
        self.assertEqual(self.parse("30살인데 더 없어요?", {**more, "set": [fact("age", [30, 30], "30살")]}, before, shown=True).intent, "search")

    def test_passing_on_a_question(self):
        self.assertTrue(self.parse("기억이 안 나요", {"intent": "skip"}, asked="age").skip)
        self.assertFalse(self.parse("기억이 안 나요", {"intent": "skip"}).skip)      # 물은 것이 없으면 넘길 것도 없다
        self.assertFalse(self.parse("나이는 왜 물어보세요?", {"intent": "search"}, asked="age").skip)

    def test_unavailable_ai_is_reported(self):
        with self.assertRaises(llm.LLMUnavailable):
            self.parse("부천 28살", llm.LLMUnavailable("한도"))

    def test_reply_wrapped_in_text_is_read(self):
        self.assertEqual(self.parse("28살", '```json\n{"age":{"value":[28,28],"quote":"28살"}}\n```').state["age"], [28, 28])


if __name__ == "__main__":
    unittest.main()
