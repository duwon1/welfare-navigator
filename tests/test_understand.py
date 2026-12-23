"""말을 조건으로 바꾸는 테스트. AI 응답은 가짜 JSON을 쓴다."""
import json
import sys
import unittest
from pathlib import Path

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
            "set": [fact("region", "부천", "부천 사는"), fact("age", [28, 28], "28살")], "topic": "월세", "terms": ["임차료"],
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
                                                     fact("region", "안드로메다", "화성"), fact("employee", "yes", "살아요"), "x", None]})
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

    def test_a_topic_made_from_a_situation_goes_with_it(self):
        pregnant = self.parse("임신 중이에요", {"set": [fact("pregnant", True, "임신 중")], "topic": "없음"}).state
        self.assertEqual(pregnant["topic"], "임신")
        self.assertEqual(self.parse("임신은 아니에요", {"set": [fact("pregnant", False, "아니에요")], "topic": "없음"}, pregnant).state["topic"], "")
        born = self.parse("지난주에 낳았어요", {"set": [fact("pregnant", False, "낳았어요"), fact("newborn", True, "낳았어요")], "topic": "없음"}, pregnant).state
        self.assertEqual(born["topic"], "출산")
        self.assertEqual(understand.without(pregnant, "pregnant")["topic"], "")
        self.assertEqual(understand.without({**pregnant, "topic": "월세"}, "pregnant")["topic"], "월세")      # 따로 말한 주제는 둔다

    def test_removing_income_leaves_nothing_behind(self):
        known = state(household=2, earnings=250, topic="월세")
        for name in ("earnings", "income"):
            self.assertEqual(understand.without(known, name), state(household=2, topic="월세"), name)
        self.assertEqual(understand.without(known, "household"), state(earnings=250, topic="월세"))
        self.assertEqual(understand.without(state(household=2, income=3), "household"), state())

    def test_ambiguous_district_needs_a_city(self):
        self.assertIsNone(self.parse("중구 살아요", {"set": [fact("region", "중구", "중구")]}).state["region"])
        self.assertEqual(self.parse("부산 중구 살아요", {"set": [fact("region", "부산 중구", "부산 중구")]}).state["region"],
                         ["부산광역시", "중구"])
        self.assertEqual(self.parse("중구요", {"set": [fact("region", "중구", "중구")]}, state(region=["서울특별시", ""])).state["region"],
                         ["서울특별시", "중구"])

    def test_terms_are_limited_to_three_and_go_with_the_topic(self):
        update = self.parse("회사에서 잘렸어요", {"topic": "해고", "terms": ["실직", "실업급여", "구직급여", "퇴직"]}, state(topic="월세", terms=["전세"]))
        self.assertEqual((update.state["topic"], update.state["terms"]), ("해고", ["실직", "실업급여", "구직급여"]))
        kept = self.parse("28살이요", {"set": [fact("age", [28, 28], "28살")], "topic": None, "terms": ["엉뚱"]}, state(topic="월세", terms=["전세"]))
        self.assertEqual((kept.state["topic"], kept.state["terms"]), ("월세", ["전세"]))

    def test_scheme_names_follow_the_topic(self):
        new = self.parse("장례 치를 돈이 없어요", {"topic": "장례비", "terms": [], "names": ["장제급여"]}).state
        self.assertEqual(new["names"], ["장제급여"])
        kept = self.parse("저는 40살이에요", {"topic": "없음", "names": ["엉뚱한 제도"]}, before=new).state
        self.assertEqual(kept["names"], ["장제급여"])
        self.assertEqual((new["need"], kept["need"]), ("장례 치를 돈이 없어요", "장례 치를 돈이 없어요"))      # 찾는 것이 바뀔 때만 바꾼다
        moved = self.parse("서울로 이사했어요", {"topic": "없음", "region": {"value": "서울", "quote": "서울"}}, before={**new, "region": BUCHEON})
        self.assertEqual((moved.state["region"][0], moved.state["topic"], moved.state["need"]), ("서울특별시", "장례비", ""))      # 옛 문장에 옛 조건이 들어 있을 수 있다
        self.assertEqual(self.parse("어머니 거요", {"target": {"value": "parent", "quote": "어머니"}}, before=new).state["need"], "")
        self.assertEqual(self.parse("어머니 거요", {"target": {"value": "parent", "quote": "어머니"}}, before=new).state["names"], ["장제급여"])

    def test_detail_question_about_shown_cards_changes_nothing(self):
        before = state(age=[28, 28], topic="월세")
        update = self.parse("그건 어디서 신청해?", {"intent": "detail", "topic": "신청", "set": [fact("employee", True, "신청")]}, before, shown=True)
        self.assertEqual((update.state, update.intent), (before, "detail"))

    def test_detail_without_cards_is_a_search(self):
        update = self.parse("국가유공자인데 틀니 지원이 궁금해요", {"intent": "detail", "topic": "틀니", "set": [fact("veteran", True, "국가유공자")]})
        self.assertEqual((update.intent, update.state), ("search", state(topic="틀니", status={"veteran": True}, need="국가유공자인데 틀니 지원이 궁금해요")))

    def test_other_counts_only_when_nothing_was_said(self):
        self.assertEqual(self.parse("안녕하세요", {"intent": "other"}).intent, "other")
        update = self.parse("아니요", {"intent": "other", "set": [fact("no_house", False, "아니요")]}, asked="no_house")
        self.assertEqual((update.intent, update.state["status"]), ("search", {"no_house": False}))

    def test_answer_to_the_question_needs_no_quote(self):
        self.assertEqual(self.parse("28", {"set": [fact("age", {"low": 28, "high": 28}, "28살")]}, asked="age").state["age"], [28, 28])
        self.assertEqual(self.parse("28", {"set": [fact("employee", True, "회사원")]}, asked="age").state["status"], {})

    def test_every_condition_has_a_slot_in_the_schema(self):
        self.parse("안녕", {"intent": "other"})
        schema = self.options["schema"]
        self.assertTrue(set(conditions.STATUS) | {"target", "region", "age", "household", "earnings", "income", "topic", "terms", "remove", "intent"} <= set(schema["properties"]))
        self.assertEqual(set(schema["required"]), set(schema["properties"]))
        self.assertIs(schema["additionalProperties"], False)

    def test_broken_reply_changes_nothing(self):
        before = state(topic="월세")
        for reply in ("그냥 말", "{깨진", "[1]"):
            with self.subTest(reply=reply):
                update = self.parse("부천 28살", reply, before)
                self.assertEqual((update.state, update.intent), (before, "unclear"))

    def test_none_word_is_not_a_topic(self):
        for word in ("없음", "", " 없음. "):
            self.assertEqual(self.parse("28살이요", {"topic": word, "set": [fact("age", [28, 28], "28살")]}, state(topic="월세")).state["topic"], "월세")

    def test_situation_itself_becomes_the_topic(self):
        for name, topic in (("job_seeking", "취업"), ("pregnant", "임신"), ("newborn", "출산"), ("pre_founder", "창업")):
            with self.subTest(name=name):
                self.assertEqual(self.parse("그래요", {"topic": "없음", "set": [fact(name, True, "그래요")]}).state["topic"], topic)
        kept = self.parse("구직 중이에요", {"topic": "없음", "set": [fact("job_seeking", True, "구직 중")]}, state(topic="월세"))
        self.assertEqual(kept.state["topic"], "월세")
        self.assertEqual(self.parse("직장인이에요", {"topic": "없음", "set": [fact("employee", True, "직장인")]}).state["topic"], "")

    def test_unavailable_ai_is_reported(self):
        with self.assertRaises(llm.LLMUnavailable):
            self.parse("부천 28살", llm.LLMUnavailable("한도"))

    def test_reply_wrapped_in_text_is_read(self):
        self.assertEqual(self.parse("28살", '```json\n{"age":{"value":[28,28],"quote":"28살"}}\n```').state["age"], [28, 28])


if __name__ == "__main__":
    unittest.main()
