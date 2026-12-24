"""대화 한 번을 처리하는 흐름 테스트. 실행: python -m unittest discover -s tests -v   (AI는 가짜, API 키 불필요)"""
import json
import logging
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cache  # noqa: E402
import chatbot  # noqa: E402
import conditions  # noqa: E402
import gov  # noqa: E402
import limits  # noqa: E402
import llm  # noqa: E402
import matcher  # noqa: E402


def item(id, name, age=(0, 120), flags=("JA0322", "JA0410"), org="보건복지부", org_type="중앙행정기관", how="주민센터 방문"):
    return {"id": id, "name": name, "summary": name + " 요약", "target": "", "benefit": name + " 내용", "how_to_apply": how,
            "deadline": "상시", "org": org, "org_type": org_type, "category": "주거", "user_type": "개인", "support_type": "현금",
            "phone": "129", "link": "https://www.gov.kr/" + id, "views": 0, "cond": {"age": list(age), "flags": list(flags)}}


ITEMS = [item(f"y{i}", f"월세 지원 청년 {i}", age=(19, 34)) for i in range(6)]
ITEMS += [item(f"o{i}", f"월세 지원 어르신 {i}", age=(65, 120)) for i in range(6)]
ITEMS += [item("b1", "부천 월세 지원", org="경기도 부천시", org_type="시군구", age=(19, 34))]
ITEMS += [item(f"f{i}", f"문화 체육 {i}") for i in range(30)]


def state(**values):
    return conditions.clean_state(values)


def understood(**reply):
    return json.dumps({"intent": "search", "set": [], "topic": None, **reply}, ensure_ascii=False), 50, "m"


def picked(*numbers, text="골랐어요.", scores=None):
    """고르기와 확인, 두 번의 답. 점수를 적지 않으면 모두 3점(가장 맞는 혜택)이다. 고른 것이 없으면 확인하지 않는다."""
    replies = [(json.dumps({"picks": [{"number": n, "gives": "", "fit": "직접"} for n in numbers]}, ensure_ascii=False), 40, "m")]
    if numbers:
        checks = [{"number": n, "outcome": "", "score": s} for n, s in enumerate(scores or [3] * len(numbers), 1)]
        replies.append((json.dumps({"want": "", "checks": checks, "text": text}, ensure_ascii=False), 30, "m"))
    return replies


class TurnBase(unittest.TestCase):
    def setUp(self):
        for clear in (cache._store.clear, limits.reset):
            clear()
            self.addCleanup(clear)
        patcher = mock.patch.object(chatbot, "_gov", gov.GovIndex(ITEMS, "2026-12-22"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def turn(self, data, *replies):
        """replies: AI가 차례로 돌려줄 답. 모자라면 테스트가 실패한다."""
        replies = [one for reply in replies for one in (reply if isinstance(reply, list) else [reply])]
        with mock.patch.object(chatbot.llm, "chat", side_effect=replies) as self.ai:
            return chatbot.turn(data)


class TurnTests(TurnBase):
    MONTHLY = understood(topic="월세")

    def test_first_message_already_shows_benefits_and_one_question(self):
        r = self.turn({"message": "월세가 부담돼요"}, self.MONTHLY, picked(1, 2, 3, text="월세 지원을 찾았어요. 나이가 어떻게 되세요?"))
        self.assertEqual((r["mode"], len(r["hits"]), len(r["maybe"]), r["total"], r["tokens"]), ("ai", 1, 2, 13, 120))
        self.assertEqual(r["answer"], "월세 지원을 찾았어요.\n" + chatbot.QUESTION_TEXT["age"])
        self.assertEqual(r["question"]["field"], "age")
        self.assertTrue(r["question"]["options"])
        self.assertEqual((r["state"]["topic"], r["state"]["asked"]), ("월세", 1))

    def test_one_message_counts_once_toward_the_daily_limit(self):
        with mock.patch.dict("os.environ", {"AI_DAILY_LIMIT": "1"}):
            r = self.turn({"message": "월세"}, self.MONTHLY, picked(1))
        self.assertEqual((r["mode"], self.ai.call_count), ("ai", 3))
        with mock.patch.dict("os.environ", {"AI_DAILY_LIMIT": "1"}):
            self.assertFalse(limits.take_daily())

    def test_used_up_daily_limit_says_tomorrow_not_later(self):
        with mock.patch.dict("os.environ", {"AI_DAILY_LIMIT": "1"}):
            limits.take_daily()
            r = self.turn({"message": "월세"}, self.MONTHLY, picked(1))
        self.assertEqual((r["mode"], r["answer"], self.ai.call_count), ("unavailable", chatbot.USED_UP, 0))
        self.assertIn("내일", r["answer"])
        self.assertIs(r["retry"], False)            # 다시 눌러도 같은 말이 나온다

    def test_a_pick_outside_the_search_result_is_counted(self):
        """낱말표로 찾은 혜택은 검색 결과(total)에 없을 수 있다. '더 보기'의 남은 수가 틀리지 않게 함께 센다"""
        with mock.patch.object(chatbot.candidates, "build", return_value=[matcher.Hit(len(ITEMS) - 1, 1.0, {})]):
            r = self.turn({"message": "월세가 부담돼요"}, self.MONTHLY, picked(1))
        self.assertEqual((r["hits"][0]["id"], r["total"]), (ITEMS[-1]["id"], 14))

    def test_a_pick_replaces_the_no_match_guidance(self):
        """글자가 걸린 혜택이 없어도 AI가 고르면, 조건을 지우라는 안내를 하지 않는다"""
        r = self.turn({"message": "뱃삯이 비싸요", "state": state(age=[30, 30])}, understood(topic="뱃삯"), picked(1))
        self.assertEqual((r["mode"], len(r["hits"]), r["loose"], r["relax"]), ("ai", 1, False, []))

    def test_no_match_is_not_claimed_when_ai_could_not_look(self):
        """글자가 걸린 혜택이 없어도 AI가 후보에서 찾을 수 있다. AI를 못 썼으면 없다고 하지 않고 다시 시도하라고 한다"""
        r = self.turn({"state": state(topic="뱃삯", age=[30, 30])}, llm.LLMUnavailable("x"))
        self.assertEqual((r["mode"], r["answer"], r["hits"], r["relax"]), ("unavailable", chatbot.TRY_LATER, [], []))

    def test_only_picked_benefits_are_shown(self):
        r = self.turn({"message": "월세가 부담돼요"}, self.MONTHLY, picked(2, 1))
        self.assertEqual((len(r["hits"]), len(r["maybe"]), r["others"], r["total"], r["mode"]), (1, 1, [], 13, "ai"))

    def test_sure_and_unsure_benefits_are_shown_apart(self):
        r = self.turn({"message": "월세가 부담돼요"}, self.MONTHLY, picked(1, 2, 3, scores=[2, 3, 1]))
        self.assertEqual(([h["id"] for h in r["hits"]], [h["id"] for h in r["maybe"]], r["others"]), (["y1"], ["y0"], []))

    def test_nothing_sure_is_said_honestly(self):
        r = self.turn({"message": "월세가 부담돼요"}, self.MONTHLY, picked(1, 2, scores=[2, 2], text="딱 맞는 혜택이에요."))
        self.assertEqual((r["hits"], len(r["maybe"]), r["others"]), ([], 2, []))
        self.assertIn("확실히 맞는 혜택은 찾지 못했어요", r["answer"])

    def test_every_pick_turned_down_shows_related_benefits(self):
        r = self.turn({"message": "월세가 부담돼요"}, self.MONTHLY, picked(1, 2, scores=[0, 0]))
        self.assertEqual((r["hits"], r["maybe"], len(r["others"]), r["total"]), ([], [], 4, 13))
        self.assertEqual(r["dropped"], ["y0", "y1"])
        self.assertFalse({"y0", "y1"} & {h["id"] for h in r["others"]})      # 버린 혜택이 다시 나오지 않는다
        self.assertIn("딱 맞는 혜택을 고르지 못했어요", r["answer"])

    def test_poor_similar_picks_do_not_replace_the_search_result(self):
        similar = json.dumps({"picks": [{"number": 1, "gives": "", "fit": "비슷"}]}, ensure_ascii=False), 60, "m"
        for score, shown in ((1, []), (2, ["y0"])):
            with self.subTest(score):
                r = self.turn({"message": f"월세가 부담돼요 {score}"}, self.MONTHLY, similar, picked(1, scores=[score])[1])      # 같은 말이면 저장해 둔 답이 나온다
                self.assertEqual((r["hits"], [h["id"] for h in r["maybe"]], bool(r["others"])), ([], shown, not shown))

    def test_failed_check_keeps_the_picks_but_not_as_sure(self):
        ask = {"message": "월세가 부담돼요"}
        for failure in (llm.LLMUnavailable("한도"), ("엉뚱한 말", 5, "m")):
            with self.subTest(failure=failure):
                r = self.turn(ask, self.MONTHLY, picked(1, 2)[0], failure)
                self.assertEqual((r["mode"], r["hits"], len(r["maybe"]), r["checked"]), ("ai", [], 2, False))
                self.assertIn("확인하지 못했어요", r["answer"])
        self.assertEqual(self.turn(ask, self.MONTHLY, picked(1, 2))["mode"], "ai")      # 실패한 답을 다른 사람에게 다시 주지 않는다

    def test_dropped_benefits_outside_the_search_do_not_change_the_count(self):
        with mock.patch.object(chatbot.candidates, "build", return_value=[matcher.Hit(len(ITEMS) - 1, 1.0, {}), matcher.Hit(0, 1.0, {})]):
            r = self.turn({"message": "월세가 부담돼요"}, self.MONTHLY, picked(1, 2, scores=[0, 3]))
        self.assertEqual((r["dropped"], r["total"]), ([], 13))

    def test_button_calls_ai_twice_and_the_same_state_uses_the_cache(self):
        data = {"state": state(topic="월세", age=[20, 29], asked=1)}
        r = self.turn(data, picked(1, 2, 3, 4))
        self.assertEqual((self.ai.call_count, r["mode"], r["tokens"]), (2, "ai", 70))
        self.assertTrue(all("어르신" not in h["name"] for h in r["hits"] + r["maybe"]))
        self.assertEqual(r["hits"][0]["matched"], ["나이"])
        self.assertEqual((self.turn(data)["mode"], self.ai.call_count), ("cache", 0))

    def test_nothing_picked_shows_related_benefits_apart(self):
        r = self.turn({"state": state(topic="월세")}, picked())
        self.assertEqual((r["hits"], len(r["others"]), r["total"]), ([], 4, 13))
        self.assertIn("딱 맞는 혜택을 고르지 못했어요", r["answer"])

    def test_more_shows_the_rest_without_ai(self):
        r = self.turn({"state": state(topic="월세"), "offset": 0, "exclude": ["y1"]})
        self.assertEqual((r["hits"], len(r["others"]), r["question"], self.ai.call_count), ([], 4, None, 0))
        seen = []
        for offset in (0, 4, 8, 12):
            seen += [h["id"] for h in self.turn({"state": state(topic="월세"), "offset": offset, "exclude": ["y1"]})["others"]]
        self.assertEqual((len(seen), len(set(seen)), "y1" in seen), (12, 12, False))

    def test_local_benefits_without_a_region_are_shown_but_not_offered_to_the_ai(self):
        local = [i for i in ITEMS if i["id"] == "b1" or i["id"].startswith("f")]
        with mock.patch.object(chatbot, "_gov", gov.GovIndex(local, "2026-12-22")):
            r = self.turn({"state": state(topic="월세")}, picked())
        self.assertEqual((r["hits"], [h["id"] for h in r["others"]]), ([], ["b1"]))
        self.assertNotIn("부천 월세 지원", str(self.ai.call_args))

    def test_plain_answer_tells_how_many_were_picked(self):
        r = self.turn({"state": state(topic="월세")}, picked(1, 2, text="받을 수 있습니다."))
        self.assertTrue(r["answer"].startswith("‘월세’ 관련 혜택 13개 중에서 가장 맞는 혜택 1개를 찾았어요."))

    def test_unknown_condition_is_marked_to_check(self):
        r = self.turn({"state": state(topic="월세", region=["경기도", ""], age=[25, 40])}, picked(1, 2, 3, 4))
        checks = {h["id"]: h["to_check"] for h in r["hits"] + r["maybe"]}
        self.assertTrue(any("나이" in c for c in checks.values()))

    def test_hearing_earnings_says_whose_they_are_and_asks_the_family_size(self):
        money = understood(topic="월세", earnings={"value": [{"amount": 250, "per": "month"}], "quote": "월 250 벌어요"})
        r = self.turn({"message": "월 250 벌어요 월세가 부담돼요"}, money, picked(1))
        self.assertIn("월 250만원을 가족 모두의 소득으로 볼게요. 다른 소득이 있으면 모두 더한 금액으로 다시 말씀해 주세요.", r["notices"])
        self.assertEqual((r["question"]["field"], r["question"]["text"]), ("household", chatbot.QUESTION_TEXT["household"]))
        r = self.turn({"message": "둘이요", "state": r["state"], "asked": "household"}, understood(household={"value": 2, "quote": "둘이요"}), picked(1))
        self.assertEqual((r["state"]["household"], r["state"]["income"] is not None, r["notices"]), (2, True, []))      # 같은 말을 또 알리지 않는다

    def test_no_earnings_at_all_is_said_plainly(self):
        r = self.turn({"message": "소득이 전혀 없어요 월세가 부담돼요"}, understood(topic="월세", earnings={"value": [{"amount": 0, "per": "month"}], "quote": "소득이 전혀 없어요"}), picked(1))
        self.assertIn("가족 모두 소득이 없는 것으로 볼게요. 다른 소득이 있으면 모두 더한 금액으로 다시 말씀해 주세요.", r["notices"])

    def test_correcting_the_amount_does_not_skip_the_family_size(self):
        """알림이 시키는 대로 금액을 다시 말하면 가족 수 질문에는 답하지 않은 것이 된다. 그래도 다시 묻는다"""
        more = understood(earnings={"value": [{"amount": 550, "per": "month"}], "quote": "550"})
        r = self.turn({"message": "합치면 550이에요", "state": state(topic="월세", earnings=250, asked=1), "asked": "household"}, more, picked(1))
        self.assertEqual((r["state"]["earnings"], r["state"]["skipped"], r["question"]["field"]), (550, [], "household"))
        moved = understood(household={"value": 3, "quote": "셋이"})
        r = self.turn({"message": "아 셋이 살아요", "state": state(topic="월세", household=2, asked=1), "asked": "earnings"}, moved, picked(1))
        self.assertEqual((r["state"]["household"], r["state"]["skipped"]), (3, []))

    def test_not_knowing_the_family_size_goes_on_without_income(self):
        r = self.turn({"message": "글쎄요", "state": state(topic="월세", earnings=250, asked=1), "asked": "household"}, understood(intent="skip"), picked(1))
        self.assertIn("household", r["state"]["skipped"])
        self.assertNotEqual((r["question"] or {}).get("field"), "household")

    def test_answering_earnings_with_a_button_or_words_counts(self):
        words = understood(earnings={"value": [{"amount": 250, "per": "month"}], "quote": "250"})
        r = self.turn({"message": "250쯤", "state": state(topic="월세", household=2, asked=1), "asked": "earnings"}, words, picked(1))
        self.assertEqual((r["state"]["earnings"], r["state"]["skipped"]), (250, []))
        r = self.turn({"message": "중위소득 80%요", "state": state(topic="월세", household=2, asked=1), "asked": "earnings"}, understood(income={"value": 80, "quote": "80%"}), picked(1))
        self.assertEqual((r["state"]["income"], r["state"]["skipped"]), (3, []))

    def test_passing_on_a_question_is_heard_by_the_ai(self):
        before = state(topic="월세", earnings=250, asked=1)
        r = self.turn({"message": "기억이 안 나요", "state": before, "asked": "household"}, understood(intent="skip"), picked(1))
        self.assertIn("household", r["state"]["skipped"])
        self.assertNotEqual((r["question"] or {}).get("field"), "household")
        r = self.turn({"message": "고마워요", "state": before, "asked": "household"}, understood(intent="other"))
        self.assertEqual((r["state"]["skipped"], r["answer"]), ([], chatbot.KEEP_GOING))

    def test_family_size_alone_is_not_answered_with_a_greeting(self):
        r = self.turn({"message": "셋이 살아요", "state": state(skipped=["topic"])}, understood(household={"value": 3, "quote": "셋이"}), picked())
        self.assertNotIn(chatbot.GREETING, r["answer"])

    def test_family_size_can_be_dropped_when_nothing_is_left(self):
        alone = gov.GovIndex([{**it, "cond": {"age": None, "flags": ["JA0404"]}} for it in ITEMS], "2026-12-22")
        with mock.patch.object(chatbot, "_gov", alone):
            r = self.turn({"state": state(topic="월세", household=3)}, picked())
        self.assertEqual([(x["field"], x["label"]) for x in r["relax"]], [("household", "가족 수")])

    def test_an_unknown_region_is_told_and_still_asked(self):
        """"중구"는 여러 도시에 있다. 말없이 버리면 지역 혜택을 하나도 못 본다"""
        where = understood(region={"value": {"sido": "모름", "sigungu": "중구"}, "quote": "중구"})
        r = self.turn({"message": "중구요", "state": state(topic="월세", asked=1), "asked": "region"}, where, picked(1))
        self.assertNotIn("region", r["state"]["skipped"])
        self.assertIn("‘중구’가 어디인지 찾지 못했어요. ‘서울 중구’처럼 시·도를 함께 말씀해 주세요.", r["notices"])

    def test_a_question_answered_with_another_fact_is_asked_again(self):
        """"어디에 사세요?"에 "저 45살이에요"라고 하면 나이를 받고, 사는 곳은 남겨 둔다"""
        before = state(topic="월세", asked=1)
        for message, heard in (("저 45살이에요", understood(age={"value": {"low": 45, "high": 45}, "quote": "45살"})), ("아 엄마 거 찾아요", understood(target={"value": "parent", "quote": "엄마"})),
                               ("그것보다 문화생활이 급해요", understood(topic="문화 체육"))):
            with self.subTest(message=message):
                r = self.turn({"message": message, "state": before, "asked": "region"}, heard, picked(1))
                self.assertEqual(r["state"]["skipped"], [])
        r = self.turn({"message": "글쎄 뭐", "state": before, "asked": "region"}, understood(intent="skip"), picked(1))
        self.assertEqual((r["state"]["skipped"], r["state"]["asked"]), (["region"], 1 + bool(r["question"])))      # 센 수는 그대로 둔다

    def test_asking_back_does_not_lose_the_question(self):
        """"나이는 왜 물어보세요?"라고 했다고 나이를 영영 묻지 않으면 안 된다"""
        r = self.turn({"message": "나이는 왜 물어보세요?", "state": state(topic="월세", asked=1), "asked": "age"}, understood(), picked(1))
        self.assertEqual((r["state"]["skipped"], r["question"]["field"]), ([], "age"))

    def test_another_situation_counts_as_the_answer(self):
        """"지금 어떤 상황이세요?"에 "아파서 쉬어요"라고 했는데 같은 질문을 또 하지 않는다"""
        r = self.turn({"message": "몸이 아파서 쉬고 있어요", "state": state(topic="월세", asked=1), "asked": "work"}, understood(intent="skip", ill={"value": True, "quote": "아파서"}), picked(1))
        self.assertEqual((r["state"]["status"], r["state"]["skipped"]), ({"ill": True}, ["work"]))

    def test_removed_conditions_are_not_asked_right_away(self):
        known = state(topic="월세", region=["경기도", "부천시"], age=[30, 30], household=2, earnings=250, status={"employee": True})
        for name, field in (("region", "region"), ("age", "age"), ("household", "household"), ("earnings", "earnings"), ("income", "earnings"), ("employee", "work")):
            with self.subTest(name=name):
                r = self.turn({"message": f"{name} 빼 주세요", "state": known}, understood(remove=[name]), picked(1))
                self.assertIn(field, r["state"]["skipped"])
                self.assertNotEqual((r["question"] or {}).get("field"), field)

    def test_asking_what_to_find_does_not_use_up_the_questions(self):
        r = self.turn({"message": "안녕하세요"}, understood(intent="other"))
        self.assertEqual((r["question"]["field"], r["state"]["asked"]), ("topic", 0))

    def test_asking_for_others_points_to_more_and_keeps_the_question(self):
        before = state(topic="월세", asked=1)
        r = self.turn({"message": "다른 건 없어?", "state": before, "asked": "age", "shown": ["y0"]}, understood(intent="more"))
        self.assertEqual((r["state"], r["question"], r["hits"], self.ai.call_count, r["answer"]), (before, None, [], 1, chatbot.SEE_MORE))
        r = self.turn({"message": "다른 건 없어? 문화생활도 궁금해", "state": before, "shown": ["y0"]}, understood(topic="문화 체육"), picked(1))
        self.assertEqual(r["state"]["topic"], "문화 체육")      # 새로 찾는 것이 있으면 찾는다

    def test_nothing_to_show_is_not_announced_as_something(self):
        with mock.patch.object(chatbot, "_gov", gov.GovIndex([item("y0", "월세 지원")], "2026-12-22")):
            r = self.turn({"message": "월세가 부담돼요"}, self.MONTHLY, picked(1, scores=[0]))
        self.assertEqual((r["hits"], r["maybe"], r["others"]), ([], [], []))
        self.assertNotIn("보여 드릴게요", r["answer"])

    def test_new_topic_allows_new_questions(self):
        r = self.turn({"message": "월세 찾아줘", "state": state(topic="문화", asked=3)}, self.MONTHLY, picked(1))
        self.assertIsNotNone(r["question"])

    def test_a_question_about_the_cards_keeps_the_screen_and_the_new_condition(self):
        r = self.turn({"message": "저 62살인데 이거 어디서 신청해요?", "state": state(topic="월세"), "shown": ["y1"]},
                      understood(intent="detail", age={"value": {"born": 0, "low": 62, "high": 62}, "quote": "62살"}), ("주민센터에서 신청하세요.", 20, "m"))
        self.assertEqual((r["state"]["age"], r["keep"], r["hits"]), ([62, 62], True, []))

    def test_detail_question_uses_only_shown_benefits(self):
        r = self.turn({"message": "그건 어디서 신청해?", "state": state(topic="월세"), "shown": ["y1"]},
                      understood(intent="detail"), ("주민센터에서 신청하세요.", 20, "m"))
        sent = str(self.ai.call_args)
        self.assertIn("월세 지원 청년 1", sent)
        self.assertNotIn("월세 지원 청년 2", sent)
        self.assertEqual((r["hits"], r["question"], r["state"]), ([], None, state(topic="월세")))

    def detail(self, question, answer, **values):
        """화면의 혜택 하나에 대해 묻고 답한다."""
        one = {**item("d1", "에너지바우처"), "benefit": "월 60,000원", "deadline": "2026. 6. 15.(월) ~ 2026. 12. 31.(목)", **values}
        with mock.patch.object(chatbot, "_gov", gov.GovIndex([one], "2026-12-22")):
            return self.turn({"message": question, "state": state(topic="월세"), "shown": ["d1"]}, understood(intent="detail"), (answer, 20, "m"))["answer"]

    def test_eligibility_is_never_promised_in_other_words(self):
        for answer in ("네, 만 65세 이상이시면 신청하실 수 있습니다.", "네, 지원 대상에 해당합니다.", "네, 해당됩니다.", "네, 대상이 되십니다.", "네, 가능합니다.", "받으실 수도 있어요.", "지원을 받게 되세요."):
            with self.subTest(answer=answer):
                self.assertEqual(self.detail("저도 받을 수 있어요?", answer), chatbot.SEE_CARD)

    def test_right_answers_about_the_benefit_are_kept(self):
        for question, answer in (("언제까지 신청해요?", "2026년 12월 31일까지입니다."), ("얼마나 줘요?", "매월 6만원을 지원합니다."), ("그건 대상이 누구예요?", "저소득 가구가 대상입니다."),
                                 ("뭘 받을 수 있어요?", "월 60,000원을 지원합니다."), ("어디서 신청해요?", "복지로에서 신청하실 수 있습니다.")):
            with self.subTest(question=question):
                self.assertEqual(self.detail(question, answer), answer)
        for answer in ("2026년 11월 30일까지입니다.", "매월 7만원을 지원합니다."):      # 자료와 다른 날짜와 금액은 전처럼 막는다
            self.assertEqual(self.detail("알려 주세요", answer), chatbot.SEE_CARD)

    def test_ai_is_told_today_and_what_is_closed(self):
        with mock.patch.object(chatbot.cards, "today", return_value=date(2027, 1, 2)):
            self.detail("그거 지금 신청할 수 있어요?", "접수가 끝났어요.")
        sent = str(self.ai.call_args)
        self.assertIn("[오늘] 2027-01-02", sent)
        self.assertIn("12. 31.(목) (접수 끝남)", sent)

    def test_saved_answer_is_not_used_the_next_day(self):
        """자정이 지나면 접수가 끝난 혜택이 있을 수 있다"""
        for day in (30, 31):
            with mock.patch.object(chatbot.cards, "today", return_value=date(2026, 12, day)):
                r = self.turn({"state": state(topic="월세", age=[28, 28])}, picked(1))
            self.assertEqual(r["mode"], "ai")

    def test_no_result_says_which_condition_to_remove(self):
        with mock.patch.object(chatbot.candidates, "build", return_value=[]):
            r = self.turn({"state": state(topic="월세", age=[50, 50])})
        self.assertEqual((r["total"], r["hits"], self.ai.call_count), (0, [], 0))
        self.assertIn({"field": "age", "label": "나이", "count": 13}, r["relax"])
        self.assertIn("찾지 못했어요", r["answer"])

    def test_topic_without_result_shows_condition_matches_apart(self):
        r = self.turn({"state": state(topic="우주여행", age=[28, 28])}, picked())      # AI가 대표 제도에서도 고르지 못했을 때
        self.assertEqual(r["total"], 0)
        self.assertTrue(r["hits"])
        self.assertTrue(r["loose"])
        self.assertIn("찾지 못했어요", r["answer"])

    def test_target_change_is_announced(self):
        r = self.turn({"message": "어머니 거요", "state": state(topic="월세", age=[30, 30])},
                      understood(target={"value": "parent", "quote": "어머니"}), picked(1))
        self.assertIsNone(r["state"]["age"])
        self.assertTrue(any("부모님" in n for n in r["notices"]))

    def test_says_conditions_were_cleared_only_when_some_were(self):
        mother = understood(topic="월세", target={"value": "parent", "quote": "어머니"})
        for before, cleared in (({}, False), ({"region": ["경기도", "부천시"]}, False), ({"age": [28, 28]}, True), ({"status": {"job_seeking": True}}, True)):
            with self.subTest(before):
                r = self.turn({"message": "어머니 월세가 걱정돼요", "state": state(topic="취업", **before)}, mother, picked(1))
                self.assertEqual((r["state"]["target"], any("비웠어요" in n for n in r["notices"])), ("parent", cleared))

    def test_rewritten_words_are_announced(self):
        r = self.turn({"message": "방값이 비싸요"}, understood(topic="방값", terms=["월세"]), picked(1))
        self.assertTrue(any("월세" in n for n in r["notices"]))
        self.assertGreater(r["total"], 0)

    def test_scheme_names_are_announced(self):
        r = self.turn({"message": "방값이 비싸요"}, understood(topic="방값", terms=["월세"], names=["월세", "월세 지원"]), picked(1))
        self.assertIn("‘월세’, ‘월세 지원’ 같은 말로도 찾아봤어요.", r["notices"])

    def test_choosing_another_topic_clears_old_scheme_names(self):
        for option in chatbot.questions.OPTIONS["topic"]:
            self.assertEqual((option["set"]["names"], option["set"]["need"]), ([], ""))

    def test_thanks_after_a_search_is_not_a_failed_search(self):
        before = state(topic="월세", age=[28, 28])
        r = self.turn({"message": "고마워요", "state": before}, understood(intent="other"))
        self.assertEqual((r["state"], r["question"], self.ai.call_count), (before, None, 1))
        self.assertIn("편하게 말씀해 주세요", r["answer"])
        self.assertNotIn("찾지 못했어요", r["answer"])

    def test_questions_about_family_say_whose_answer_is_needed(self):
        r = self.turn({"state": state(topic="월세", target="parent")}, picked(1))
        self.assertEqual((r["question"]["field"], r["question"]["text"]), ("age", "부모님 기준으로 알려 주세요. " + chatbot.QUESTION_TEXT["age"]))
        self.assertTrue(r["answer"].endswith(r["question"]["text"]))

    def test_detail_answer_may_describe_the_benefit(self):
        def detail(text):
            cache._store.clear()
            return self.turn({"message": "뭘 줘요?", "state": state(topic="월세"), "shown": ["y1"]}, understood(intent="detail"), (text, 20, "m"))["answer"]
        for fine in ("월세를 지원받을 수 있습니다.", "무주택 청년이 대상입니다."):
            self.assertEqual(detail(fine), fine)
        for bad in ("고객님은 받으실 수 있어요.", "자격이 됩니다.", "매달 20만원을 줘요."):
            self.assertEqual(detail(bad), chatbot.SEE_CARD)

    def test_detail_answer_never_judges_when_asked_about_oneself(self):
        def detail(message, text):
            cache._store.clear()
            return self.turn({"message": message, "state": state(topic="월세"), "shown": ["y1"]}, understood(intent="detail"), (text, 20, "m"))["answer"]
        for message in ("저도 받을 수 있어요?", "저 해당되나요", "제가 대상이에요?", "신청하면 될까요?"):
            for bad in ("받을 수 있습니다.", "신청 대상입니다."):
                with self.subTest(message=message, bad=bad):
                    self.assertEqual(detail(message, bad), chatbot.SEE_CARD)
        for bad in ("네, 받을 수 있습니다", "네, 28살이시면 이 혜택을 받을 수 있어요", "예. 신청 대상입니다"):
            with self.subTest(bad=bad):
                self.assertEqual(detail("이거 어때요, 28살인데", bad), chatbot.SEE_CARD)
        self.assertEqual(detail("저도 받을 수 있어요?", "월세를 지원하는 제도예요."), "월세를 지원하는 제도예요.")

    def test_greeting_asks_what_to_find(self):
        r = self.turn({"message": "안녕하세요"}, understood(intent="other"))
        self.assertEqual((r["hits"], r["question"]["field"], self.ai.call_count), ([], "topic", 1))

    def test_empty_request(self):
        r = self.turn({"message": "   "})
        self.assertEqual((r["hits"], r["question"]["field"]), ([], "topic"))


class ReplyGuardTests(TurnBase):
    def reply(self, text):
        return self.turn({"message": "월세"}, TurnTests.MONTHLY, picked(1, text=text))

    def test_promise_of_eligibility_is_replaced(self):
        for bad in ("이 혜택을 받을 수 있습니다.", "월세 지원을 받으실 수 있어요!", "지원 대상이에요.", "자격이 됩니다."):
            with self.subTest(bad=bad):
                cache._store.clear()
                r = self.reply(bad)
                self.assertNotIn(bad, r["answer"])
                self.assertEqual(r["total"], 13)

    def test_invented_number_is_replaced(self):
        self.assertNotIn("20만원", self.reply("매달 20만원을 주는 혜택이에요.")["answer"])

    def test_normal_reply_is_kept_and_question_is_always_there(self):
        r = self.reply("월세 지원 13개를 찾았어요.")
        self.assertTrue(r["answer"].startswith("월세 지원 13개를 찾았어요."))
        self.assertIn("?", r["answer"])


class AiRequiredTests(TurnBase):
    """AI 서비스이므로 AI를 못 쓰면 흉내 내지 않고 안내만 한다."""

    def test_ai_failure_only_gives_guidance_and_keeps_the_state(self):
        before = state(topic="문화", age=[28, 28])
        r = self.turn({"message": "월세", "state": before}, llm.LLMUnavailable("한도"))
        self.assertEqual((r["mode"], r["hits"], r["state"]), ("unavailable", [], before))
        self.assertIn("다시", r["answer"])

    def test_failure_while_picking_only_gives_guidance(self):
        before = state(topic="문화", age=[28, 28])
        for data, replies in (({"message": "월세", "state": before}, [TurnTests.MONTHLY]), ({"state": before}, [])):
            for failure in (llm.LLMUnavailable("한도"), ("엉뚱한 말", 5, "m")):
                with self.subTest(data=data, failure=failure):
                    r = self.turn(data, *replies, failure)
                    self.assertEqual((r["mode"], r["hits"], r["others"], r["question"], r["state"]), ("unavailable", [], [], None, before))
                    self.assertIn("다시 시도", r["answer"])

    def test_unclear_reply_asks_to_say_it_again(self):
        r = self.turn({"message": "월세"}, ("엉뚱한 말", 5, "m"))
        self.assertEqual((r["mode"], r["hits"]), ("unavailable", []))
        self.assertIn("다시 한번", r["answer"])


class CacheTests(TurnBase):
    def test_same_message_and_state_uses_the_cache(self):
        self.turn({"message": "월세"}, TurnTests.MONTHLY, picked(1))
        again = self.turn({"message": " 월세 "})
        self.assertEqual((again["mode"], again["tokens"], again["total"], self.ai.call_count), ("cache", 0, 13, 0))

    def test_different_state_does_not_share_the_cache(self):
        self.turn({"message": "월세"}, TurnTests.MONTHLY, picked(1))
        self.turn({"message": "월세", "state": state(age=[28, 28])}, TurnTests.MONTHLY, picked(1))
        self.assertEqual(self.ai.call_count, 3)


class NoDataTests(unittest.TestCase):
    def test_missing_data_is_said_plainly(self):
        with mock.patch.object(chatbot, "_gov", None):
            r = chatbot.turn({"message": "월세"})
        self.assertEqual((r["mode"], r["hits"]), ("unavailable", []))
        self.assertIn("혜택 자료", r["answer"])


class BadInputTests(TurnBase):
    def test_strange_values_do_not_break(self):
        for data in ({"message": 5}, {"state": "x"}, {"message": "월세", "shown": "y1"}, {"shown": [1, {}], "message": "그건 뭐야"},
                     {"offset": -3}, {"offset": "4"}, {"offset": 10**9, "state": state(topic="월세")}, {"asked": []}, {},
                     {"exclude": "y1", "state": state(topic="월세")}, {"exclude": [1, {}], "state": state(topic="월세")},
                     {"state": {"topic": "월세", "terms": []}}):
            with self.subTest(data=data):
                self.assertIn("answer", self.turn(data, *[understood()] * 2))

    def test_long_message_is_cut(self):
        self.turn({"message": "월" * 5000}, understood(topic="월세"), picked(1))
        self.assertLessEqual(len(self.ai.call_args_list[0].args[0][-1]["content"]), chatbot.MAX_INPUT_CHARS)


class LLMTests(unittest.TestCase):
    """같은 Gemini 키로 가벼운 모델 둘을 쓴다. 하나가 안 되면 다른 하나로 넘어간다."""

    def setUp(self):
        quiet = mock.patch.multiple(llm.logger, handlers=[logging.NullHandler()], propagate=False)
        quiet.start()
        self.addCleanup(quiet.stop)

    def ask(self, key="", **call):
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": key}), mock.patch.object(llm, "_call_gemini", **call or {"return_value": ("젬", 5)}):
            return llm.chat([{"role": "user", "content": "hi"}])

    def test_no_key_raises_unavailable(self):
        with self.assertRaises(llm.LLMUnavailable):
            self.ask()

    def test_answer_comes_with_tokens_and_the_model_name(self):
        self.assertEqual(self.ask("b"), ("젬", 5, "gemini-3.5-flash-lite"))

    def test_only_light_models_are_used(self):
        used = []
        fail = lambda key, model, *_: used.append(model) or (_ for _ in ()).throw(RuntimeError("429"))
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "b"}), mock.patch.object(llm, "_call_gemini", side_effect=fail), self.assertRaises(llm.LLMUnavailable):
            llm.chat([{"role": "user", "content": "hi"}], schema={"type": "object"})
        self.assertEqual(used, ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"])

    def tried(self, *outcomes):
        """AI를 부를 때마다 차례로 일어날 일. (부른 순서, 쉰 시간, 결과)를 돌려준다. 결과가 없으면 모두 실패한 것이다."""
        order, left = [], list(outcomes)

        def call(key, model, *_):
            order.append({"gemini-3.5-flash-lite": "3.5", "gemini-3.1-flash-lite": "3.1"}[model])
            outcome = left.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome, 5
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "b"}), mock.patch.object(llm.time, "sleep") as sleep, \
             mock.patch.object(llm, "_call_gemini", side_effect=call):
            try:
                text = llm.chat([{"role": "user", "content": "hi"}])[0]
            except llm.LLMUnavailable:
                text = None
        return order, sum(c.args[0] for c in sleep.call_args_list), text

    BUSY = llm.urllib.error.HTTPError("https://x", 503, "busy", {}, None)
    LIMIT = llm.urllib.error.HTTPError("https://x", 429, "limit", {}, None)

    def test_a_busy_gemini_model_hands_over_to_the_other_one(self):
        """붐비는 것도 한도도 모델마다 따로다. 같은 키로 다른 가벼운 모델을 먼저 쓴다"""
        for error in (self.BUSY, self.LIMIT):
            with self.subTest(error=error):
                self.assertEqual(self.tried(error, "젬"), (["3.5", "3.1"], 0, "젬"))

    def test_busy_models_are_asked_again_after_a_short_rest(self):
        """503은 잠깐 붐빈 것이라 조금 뒤에는 되는 일이 많다"""
        self.assertEqual(self.tried(self.BUSY, self.BUSY, "젬"), (["3.5", "3.1", "3.5"], 1, "젬"))
        self.assertEqual(self.tried(*[self.BUSY] * 5, "젬"), (["3.5", "3.1"] * 3, 3, "젬"))
        self.assertEqual(self.tried(*[self.BUSY] * 6), (["3.5", "3.1"] * 3, 3, None))

    def test_a_used_up_model_does_not_stop_the_busy_one(self):
        self.assertEqual(self.tried(self.LIMIT, self.BUSY, "젬"), (["3.5", "3.1", "3.1"], 1, "젬"))

    def test_failures_that_will_repeat_are_not_asked_again(self):
        for error in (self.LIMIT, TimeoutError(), llm.urllib.error.HTTPError("https://x", 400, "bad key", {}, None)):
            with self.subTest(error=error):
                self.assertEqual(self.tried(error, error), (["3.5", "3.1"], 0, None))

    def test_second_gemini_model_can_be_turned_off(self):
        """정확도를 잴 때는 모델이 섞이면 안 된다"""
        with mock.patch.dict("os.environ", {"GEMINI_MODEL_2": ""}):
            self.assertEqual(self.tried(self.LIMIT)[0], ["3.5"])

    def test_every_failure_is_logged_without_the_key(self):
        """Vercel 기록에서 어느 AI가 왜 실패했는지 볼 수 있어야 한다"""
        with self.assertLogs(llm.logger, "WARNING") as logs:
            self.tried(self.BUSY, "젬")
        self.assertEqual(logs.output, ["WARNING:llm:AI 실패: gemini-3.5-flash-lite HTTPError 503"])

    def test_gemini_is_held_to_the_schema(self):
        reply = mock.MagicMock()
        reply.__enter__.return_value.read.return_value = json.dumps(
            {"candidates": [{"content": {"parts": [{"text": "{}"}]}}], "usageMetadata": {"totalTokenCount": 7}}).encode()
        schema = {"type": "object", "properties": {"topic": {"type": "string"}}}
        with mock.patch.object(llm.urllib.request, "urlopen", return_value=reply) as urlopen:
            result = llm._call_gemini("k", "gemini-3.5-flash-lite", [{"role": "user", "content": "hi"}], 100, schema)
        config = json.loads(urlopen.call_args.args[0].data)["generationConfig"]
        self.assertEqual(result, ("{}", 7))
        self.assertEqual(config, {"maxOutputTokens": 100, "responseFormat": {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}}})

    def test_a_slow_provider_does_not_keep_the_visitor_waiting(self):
        with mock.patch.object(llm.urllib.request, "urlopen", side_effect=TimeoutError) as urlopen, self.assertRaises(TimeoutError):
            llm._call_gemini("k", "m", [], 10, None)
        self.assertEqual((urlopen.call_args.kwargs["timeout"], llm.TIMEOUT), (20, 20))

    def test_error_message_tells_the_status_code(self):
        error = llm.urllib.error.HTTPError("https://x", 429, "too many", {}, None)
        with self.assertRaises(llm.LLMUnavailable) as ctx:
            self.ask("b", side_effect=error)
        self.assertIn("429", str(ctx.exception))

    def test_error_message_never_contains_key(self):
        with self.assertRaises(llm.LLMUnavailable) as ctx:
            self.ask("SECRETKEY", side_effect=RuntimeError("bad SECRETKEY"))
        self.assertNotIn("SECRETKEY", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
