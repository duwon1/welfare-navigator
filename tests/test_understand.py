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
        self.assertTrue(set(conditions.STATUS) | {"target", "region", "age", "income", "topic", "terms", "remove", "intent"} <= set(schema["properties"]))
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
