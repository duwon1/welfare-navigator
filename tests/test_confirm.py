"""고른 혜택을 읽고 가장 맞는 것과 함께 살펴볼 것을 가르는 테스트. AI 응답은 가짜 JSON을 쓴다."""
import datetime
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import conditions  # noqa: E402
import confirm  # noqa: E402
import gov  # noqa: E402
import llm  # noqa: E402
from matcher import Hit  # noqa: E402


def item(n, **values):
    return {"id": f"b{n}", "name": f"혜택 {chr(0xAC00 + n)}", "summary": "요약", "target": "대상 글", "benefit": "매달 20만원", "org": "보건복지부",
            "org_type": "중앙행정기관", "deadline": "상시", "views": 0, "source": "정부24", "cond": None, **values}


ITEMS = [item(n) for n in range(6)]                 # 앞의 넷을 고르고, 나머지 둘은 고르지 않은 후보
INDEX = gov.GovIndex(ITEMS)
PICKS = [Hit(n, 100.0 - n, {}) for n in range(4)]
POOL = [*PICKS, Hit(4, 1.0, {}), Hit(5, 1.0, {})]
NAMES = [ITEMS[h.idx]["name"] for h in POOL]


def state(**values):
    return conditions.clean_state({"topic": "생활비", **values})


class ConfirmTests(unittest.TestCase):
    def check_raw(self, reply, message="생활비가 걱정이에요", question="", st=None, index=INDEX, picks=PICKS, pool=POOL, **options):
        def chat(messages, **kwargs):
            self.sent, self.options = "\n".join(m["content"] for m in messages), kwargs
            if isinstance(reply, Exception):
                raise reply
            return reply, 30, "fake"
        return confirm.check(index, picks, pool, st or state(), message, 39, question, chat, **options)

    def check(self, scores, text="골랐어요.", **kwargs):
        """scores: 후보 번호 순서대로 매긴 점수"""
        rows = [{"number": n, "outcome": "", "score": s} for n, s in enumerate(scores, 1)]
        return self.check_raw(json.dumps({"want": "", "checks": rows, "text": text}, ensure_ascii=False), **kwargs)

    def test_only_sure_ones_go_to_the_top_and_poor_ones_are_dropped(self):
        got = self.check([2, 3, 1, 0])
        self.assertEqual((got.best, got.maybe, got.dropped, got.text, got.tokens, got.done), ([PICKS[1]], [PICKS[0]], PICKS[2:], "골랐어요.", 30, True))

    def test_only_one_at_the_top_and_the_rest_are_not_lost(self):
        """실제 Gemini로 재니 첫째는 95%, 둘째는 89%가 맞았다. 둘째부터는 아래 칸의 맨 앞에 둔다"""
        got = self.check([2, 3, 2, 3])
        self.assertEqual((got.best, got.maybe), ([PICKS[1]], [PICKS[3], PICKS[0], PICKS[2]]))

    def test_nothing_sure_leaves_the_top_empty_without_ai_text(self):
        got = self.check([2, 1, 2, 0])
        self.assertEqual((got.best, got.maybe, got.text), ([], [PICKS[0], PICKS[2]], ""))

    def test_weak_picks_are_shown_only_when_nothing_else_is_left(self):
        """확인이 엄격해 맞는 혜택까지 1점을 받을 때가 있다. 그래도 고르지 않은 검색 결과보다는 낫다"""
        got = self.check([1, 0, 1, 0])
        self.assertEqual((got.best, got.maybe, got.dropped, got.text), ([], [PICKS[0], PICKS[2]], [PICKS[1], PICKS[3]], ""))
        self.assertEqual(self.check([1, 2, 1, 0]).maybe, [PICKS[1]])

    def test_unchecked_benefits_are_never_called_sure(self):
        """확인하지 못했으면 버리지도, 확실하다고 하지도 않는다"""
        for reply in (llm.LLMUnavailable("한도"), "엉뚱한 말", '{"checks": "3"}', "[1]"):
            with self.subTest(reply=reply):
                got = self.check_raw(reply)
                self.assertEqual((got.best, got.maybe, got.dropped, got.text, got.done), ([], PICKS, [], "", False))
        self.assertEqual((self.check([3]).best, self.check([3]).maybe), (PICKS[:1], PICKS[1:]))      # 점수를 빠뜨린 후보

    def test_strange_scores_count_as_unchecked(self):
        """없는 번호, 글자 점수, 범위 밖 점수, 같은 번호에 다른 점수"""
        rows = [{"number": 9, "score": 3}, {"number": True, "score": 3}, "x", {"number": 1, "score": 3}, {"number": 2, "score": "3"},
                {"number": 3, "score": -1}, {"number": 4, "score": 3}, {"number": 4, "score": 0}]
        got = self.check_raw(json.dumps({"checks": rows, "text": "골랐어요."}, ensure_ascii=False))
        self.assertEqual((got.best, got.maybe, got.dropped), (PICKS[:1], PICKS[1:], []))

    def test_unusable_text_is_dropped_but_benefits_stay(self):
        for bad in ("받을 수 있습니다.", "매달 20만원이에요.", f"{NAMES[1]}도 있어요.", f"{NAMES[1].replace(' ', '')}도 있어요.", "", None,
                    "받으실 수 있는 혜택을 골라 봤어요.", "지원받으실 수 있을 거예요.", f"{NAMES[5]}도 알아보세요.", "2개를 골랐어요."):      # 고르지 않은 후보의 이름, 화면과 다를 수 있는 개수
            with self.subTest(bad=bad):
                got = self.check([3, 2, 0, 0], bad)
                self.assertEqual((got.best, got.maybe, got.text), ([PICKS[0]], [PICKS[1]], ""))

    def test_numbers_the_user_or_the_code_knows_are_allowed(self):
        text = f"39개 중에서 골라 봤어요. {NAMES[0]}부터 보세요."
        self.assertEqual(self.check([3, 3], text).text, text)
        self.assertEqual(self.check([3], "월세 50만원이 부담되시는군요.", message="월세 50만원이 부담돼요").text, "월세 50만원이 부담되시는군요.")

    def test_amount_is_not_allowed_just_because_the_age_has_the_same_number(self):
        twenties = state(age=[20, 29])
        for bad in ("매달 20만원씩 드려요.", "20 % 할인해요.", "20개월 동안 지원해요."):
            with self.subTest(bad=bad):
                self.assertEqual(self.check([3], bad, st=twenties).text, "")
        self.assertEqual(self.check([3], "20대시군요. 골라 봤어요.", st=twenties).text, "20대시군요. 골라 봤어요.")
        for bad in ("월세 50만원을 지원하는 혜택이에요.", "28살이신 분께 도움이 될 거예요."):      # 앞에서 한 말의 숫자는 자료에 있는 숫자가 아니다
            self.assertEqual(self.check([3], bad, message="", st=state(need="28살인데 월세 50만원이 부담돼요")).text, "")

    def test_telling_to_check_is_not_a_promise(self):
        text = "받을 수 있는지는 공식 사이트에서 확인해 주세요."
        self.assertEqual(self.check([3], text).text, text)

    def test_other_name_inside_the_best_name_is_fine(self):
        index = gov.GovIndex([item(1, name="첫만남이용권 지원"), item(2, name="첫만남이용권")])
        self.assertEqual(self.check([3, 2], "첫만남이용권 지원이 있어요.", index=index, picks=PICKS[:2], pool=PICKS[:2]).text, "첫만남이용권 지원이 있어요.")

    def test_short_names_of_other_benefits_are_noticed(self):
        """자료의 이름은 '주거급여 (맞춤형 급여)'인데 AI는 '주거급여'라고 줄여 말한다"""
        index = gov.GovIndex([item(1, name="긴급복지 주거지원"), item(2, name="주거급여 (맞춤형 급여)"), item(3, name="재난적 의료비 지원 사업"), item(4, name="긴급복지 주거지원 사업")])
        kwargs = dict(index=index, picks=PICKS[:2], pool=PICKS[:4])
        for bad in ("주거급여가 도움이 될 만한 혜택이에요.", "재난적 의료비 지원도 살펴보세요."):
            with self.subTest(bad=bad):
                self.assertEqual(self.check([3, 0], bad, **kwargs).text, "")
        self.assertEqual(self.check([3, 0], "긴급복지 주거지원이 도움이 될 만해요.", **kwargs).text, "긴급복지 주거지원이 도움이 될 만해요.")

    def test_amounts_written_in_words_are_checked_too(self):
        for bad in ("최대 백만원까지 지원하는 혜택이에요.", "매달 이십만 원을 지원해요.", "수백만원이 들어요."):
            with self.subTest(bad=bad):
                self.assertEqual(self.check([3], bad).text, "")
        for good in ("생활비 지원이 필요하시군요.", "일원화된 창구에서 도와드려요.", "직원분께 물어보세요."):
            with self.subTest(good=good):
                self.assertEqual(self.check([3], good).text, good)

    def test_only_the_question_of_the_buttons_is_asked(self):
        for said, expected in (("골랐어요.", "골랐어요.\n무주택이세요?"), ("많이 부담되시죠? 골랐어요.", "많이 부담되시죠? 골랐어요.\n무주택이세요?"),
                               ("골랐어요. 혹시 혼자 사시나요? 알려 주시면 더 잘 찾아 드릴게요.", "골랐어요.\n무주택이세요?"),
                               ("골랐어요. 혼자 사세요?", "골랐어요.\n무주택이세요?"), ("혼자 사세요?", "")):
            with self.subTest(said=said):
                self.assertEqual(self.check([3], said, question="무주택이세요?").text, expected)
        self.assertNotIn("무주택이세요?", self.sent)

    def test_ai_is_told_today_and_the_deadline(self):
        """날짜를 모르면 이미 끝난 사업을 가려낼 수 없다"""
        index = gov.GovIndex([item(0, deadline="2023년 가입자까지")])
        with mock.patch.object(confirm.cards, "today", return_value=datetime.date(2026, 12, 23)):
            self.check([3], index=index, picks=PICKS[:1], pool=PICKS[:1])
        self.assertIn("[오늘] 2026-12-23", self.sent)
        self.assertIn("기한: 2023년 가입자까지", self.sent)

    def test_closed_benefit_never_goes_to_the_top(self):
        """AI가 3점을 주어도 접수가 끝났으면 지금 신청할 수 없다"""
        index = gov.GovIndex([item(0, deadline="2026. 4. 1. ~ 2026. 5. 6."), item(1)])
        with mock.patch.object(confirm.cards, "today", return_value=datetime.date(2026, 12, 23)):
            got = self.check([3, 3], index=index, picks=PICKS[:2], pool=PICKS[:2])
            self.assertEqual((got.best, got.maybe), ([PICKS[1]], [PICKS[0]]))
            self.assertIn("(접수 끝남)", self.sent)
            got = self.check([1, 2], index=index, picks=PICKS[:2], pool=PICKS[:2])
            self.assertEqual(got.dropped, [PICKS[0]])      # 접수가 끝났다고 점수가 오르지는 않는다

    def test_picks_that_were_only_similar_need_two_points(self):
        """"직접"이 하나도 없어 넘어온 것은 1점이거나 확인하지 못했으면 보여 주지 않는다 ('고양이 중성화'에 긴급복지가 나왔다)"""
        got = self.check([1, 1, 2, 0], direct=False)
        self.assertEqual((got.best, got.maybe, got.dropped), ([], [PICKS[2]], [PICKS[0], PICKS[1], PICKS[3]]))
        got = self.check([1, 1, 1, 0], direct=False)
        self.assertEqual((got.best, got.maybe, got.done), ([], [], True))
        got = self.check_raw(llm.LLMUnavailable("한도"), direct=False)
        self.assertEqual((got.best, got.maybe, got.dropped, got.done), ([], [], [], False))      # 읽지 못한 것을 버렸다고 하지도 않는다

    def test_closed_benefit_comes_last_even_when_all_are_poor(self):
        index = gov.GovIndex([item(0, deadline="2026. 4. 1. ~ 2026. 5. 6."), item(1)])
        with mock.patch.object(confirm.cards, "today", return_value=datetime.date(2026, 12, 23)):
            self.assertEqual(self.check([1, 1], index=index, picks=PICKS[:2], pool=PICKS[:2]).maybe, [PICKS[1], PICKS[0]])

    def test_scores_for_numbers_that_do_not_exist_are_not_a_check(self):
        reply = json.dumps({"want": "", "checks": [{"number": 9, "outcome": "", "score": 3}], "text": "골랐어요."}, ensure_ascii=False)
        got = self.check_raw(reply)
        self.assertEqual((got.best, got.maybe, got.done), ([], PICKS, False))

    def test_ai_reads_the_whole_content_of_each_pick(self):
        index = gov.GovIndex([item(0, cond={"age": [65, 120], "flags": []}), item(1, org="경기도 부천시", org_type="시군구"), item(2, source="복지로", target="검색용 주제")])
        self.check([3, 3, 3], index=index, picks=PICKS[:3], pool=PICKS[:3], st=state(age=[70, 70]))
        for expected in ("[사용자의 말] 생활비가 걱정이에요", "나이: 70세", "내용: 요약 / 매달 20만원", "대상: 대상 글", "65~120세", "보건복지부 (전국)", "경기도 부천시 (이 지역만)", "대상: 자료에 없음"):
            self.assertIn(expected, self.sent)
        self.assertNotIn("검색용 주제", self.sent)
        self.assertEqual(self.options["schema"], confirm.SCHEMA)


if __name__ == "__main__":
    unittest.main()
