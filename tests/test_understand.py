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
    def parse(self, message, reply, before=None, asked=None):
        self.sent = []

        def chat(messages, **kwargs):
            self.sent.append(messages)
            if isinstance(reply, Exception):
                raise reply
            return (reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)), 70, "fake"
        return understand.parse(INDEX, message, before or state(), asked, chat)

    def test_conditions_are_read(self):
        update = self.parse("부천 사는 28살인데 월세가 부담돼요", {
            "set": [fact("region", "부천", "부천 사는"), fact("age", [28, 28], "28살")], "topic": "월세", "terms": ["임차료"],
            "intent": "search"})
        self.assertEqual(update.state, state(region=BUCHEON, age=[28, 28], topic="월세", terms=["임차료"]))
        self.assertEqual((update.intent, update.dropped, update.tokens), ("search", [], 70))

    def test_condition_without_quote_in_message_is_dropped(self):
        update = self.parse("월세가 부담돼요", {"set": [fact("no_house", True, "집이 없어요"), fact("age", [28, 28], ""),
                                                  {"field": "job_seeking", "value": True}], "topic": "월세"})
        self.assertEqual(update.state, state(topic="월세"))
        self.assertEqual(update.dropped, ["no_house", "age", "job_seeking"])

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

    def test_other_and_detail_do_not_change_the_state(self):
        before = state(age=[28, 28], topic="월세")
        for intent in ("other", "detail"):
            update = self.parse("그건 어디서 신청해?", {"intent": intent, "topic": "신청", "set": [fact("employee", True, "신청")]}, before)
            self.assertEqual((update.state, update.intent), (before, intent))

    def test_broken_reply_falls_back_without_ai(self):
        for reply in ("그냥 말", "{깨진", "[1]", llm.LLMUnavailable("한도")):
            with self.subTest(reply=reply):
                self.assertEqual(self.parse("부천 28살", reply).state["age"], [28, 28])

    def test_reply_wrapped_in_text_is_read(self):
        self.assertEqual(self.parse("28살", '```json\n{"set":[{"field":"age","value":[28,28],"quote":"28살"}]}\n```').state["age"], [28, 28])


class WithoutAiTests(unittest.TestCase):
    def parse(self, message, before=None, asked=None):
        return understand.parse_without_ai(INDEX, message, before or state(), asked)

    def test_age_and_region(self):
        update = self.parse("부천 사는 28살인데 월세가 부담돼요")
        self.assertEqual((update.state["region"], update.state["age"]), (BUCHEON, [28, 28]))
        self.assertIn("월세", update.state["topic"])
        self.assertEqual(self.parse("30대예요").state["age"], [30, 39])

    def test_two_ages_are_not_guessed(self):
        self.assertIsNone(self.parse("저는 40살 어머니는 70살").state["age"])

    def test_money_is_not_age(self):
        self.assertIsNone(self.parse("월세가 50만원이에요").state["age"])

    def test_short_answers(self):
        self.assertEqual(self.parse("28", asked="age").state["age"], [28, 28])
        self.assertIsNone(self.parse("28").state["age"])
        self.assertEqual(self.parse("네", asked="no_house").state["status"], {"no_house": True})
        self.assertEqual(self.parse("아니요", asked="no_house").state["status"], {"no_house": False})
        self.assertEqual(self.parse("네", state(topic="월세"), asked="no_house").state["topic"], "월세")

    def test_everyday_words_bring_official_names(self):
        for message, term in (("아기가 태어났어요", "첫만남이용권"), ("취업 준비 중이에요", "국민취업지원제도"),
                              ("부모님이 치매가 의심돼요", "치매"), ("겨울에 난방비가 너무 많이 나와요", "에너지바우처")):
            with self.subTest(message=message):
                terms = self.parse(message).state["terms"]
                self.assertTrue(any(term in t for t in terms), terms)
        self.assertEqual(self.parse("오늘 날씨 어때").state["terms"], [])
        fired = self.parse("회사에서 잘렸어요").state
        self.assertEqual(fired["topic"], fired["terms"][0])      # 남는 낱말이 없으면 제도 이름을 찾는 내용으로 쓴다

    def test_clear_words_about_the_person(self):
        self.assertEqual(self.parse("취준생이야").state["status"], {"job_seeking": True})
        self.assertEqual(self.parse("저는 직장인이에요").state["status"], {"employee": True})
        self.assertEqual(self.parse("대학생 지원이 뭐예요").state["status"], {})
        update = self.parse("어머니 병원비가 많이 나와요", state(age=[30, 30], region=BUCHEON))
        self.assertEqual((update.state["target"], update.state["age"], update.state["region"], update.state["topic"]),
                         ("parent", None, BUCHEON, "병원비"))
        self.assertEqual(self.parse("저는 40살 어머니는 70살").state["target"], "me")

    def test_topic_is_reduced_to_key_words(self):
        for message, topic in (("월세가 부담돼요", "월세"), ("부천 사는 28살인데 월세가 너무 비싸요", "월세"),
                               ("에어컨 수리비를 도와주는 게 있나요", "에어컨 수리비"), ("틀니 비용이 걱정이에요", "틀니 비용"),
                               ("자동차세 감면", "자동차세 감면")):
            with self.subTest(message=message):
                self.assertEqual(self.parse(message).state["topic"], topic)

    def test_message_with_only_conditions_keeps_the_topic(self):
        for message in ("부천 살아요 28살이에요", "28살이요", "부천이요", "30대인데요", "경기도 부천시입니다"):
            with self.subTest(message=message):
                self.assertEqual(self.parse(message, state(topic="월세")).state["topic"], "월세")


if __name__ == "__main__":
    unittest.main()
