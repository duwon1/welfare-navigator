"""화면의 혜택에 대한 질문에 답하는 테스트. AI 응답은 가짜 JSON을 쓴다."""
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import answer  # noqa: E402

VOUCHER = {"name": "에너지바우처", "org": "산업통상자원부", "summary": "냉난방비를 보탭니다", "benefit": "세대마다 60,000원 이용권", "target": "생계급여를 받는 세대 중 노인이 있는 세대",
           "how_to_apply": "주민센터 방문", "deadline": "2026. 6. 15. ~ 2026. 12. 31.", "phone": "1600-3190", "source": "정부24"}
RENT = {**VOUCHER, "name": "월세 지원", "benefit": "매달 200,000원", "target": "주제: 주거", "source": "복지로", "deadline": ""}


class AnswerTests(unittest.TestCase):
    def ask(self, message="얼마나 줘요?", items=(VOUCHER, RENT), raw=None, **reply):
        reply = {"number": 1, "asks_eligibility": False, "quote": "세대마다 60,000원 이용권", "answer": "세대마다 60,000원을 이용권으로 드려요.", **reply}

        def chat(messages, **kwargs):
            self.sent, self.options = "\n".join(m["content"] for m in messages), kwargs
            return raw or json.dumps(reply, ensure_ascii=False), 20, "m"
        text, tokens = answer.reply(list(items), chat, message)
        self.assertEqual(tokens, 20)
        return text

    def test_an_answer_backed_by_the_data_is_shown(self):
        self.assertEqual(self.ask(), "세대마다 60,000원을 이용권으로 드려요.")
        self.assertEqual(self.ask(quote="주민센터\n방문", answer=" 주민센터에 가시면 돼요. "), "주민센터에 가시면 돼요.")      # 빈칸은 달라도 된다

    def test_a_number_that_is_not_in_the_quote_shows_the_quote_itself(self):
        self.assertEqual(self.ask(answer="6만원을 드려요."), "자료에는 이렇게 적혀 있어요. “세대마다 60,000원 이용권”")
        self.assertEqual(self.ask(quote="주민센터 방문", answer="7월까지 주민센터로 가세요."), "자료에는 이렇게 적혀 있어요. “주민센터 방문”")

    def test_numbers_are_compared_whole(self):
        """'1,200,000원'을 1과 200과 000으로 쪼개면 '200만원'도 맞는 숫자가 된다"""
        rent = {**VOUCHER, "benefit": "월 1,200,000원 지원", "deadline": "2026.1.2.까지"}
        for quote, text, fine in (("월 1,200,000원 지원", "월 200만원을 지원해요.", False), ("월 1,200,000원 지원", "월 1원을 지원해요.", False), ("월 1,200,000원 지원", "월 1200000원을 지원해요.", True),
                                  ("월 1,200,000원 지원", "월 1,200,000원을 지원해요.", True), ("2026.1.2.까지", "2월 1일까지예요.", False)):
            with self.subTest(text=text):
                self.assertEqual(self.ask(items=[rent], quote=quote, answer=text), text if fine else f"자료에는 이렇게 적혀 있어요. “{quote}”")

    def test_a_long_target_is_cut(self):
        got = self.ask("저도 돼요?", items=[{**VOUCHER, "target": "가" * 900}], asks_eligibility=True)
        self.assertLess(len(got), 400)
        self.assertTrue(got.endswith("…”"))

    def test_nothing_is_said_without_a_quote_from_the_data(self):
        for wrong in ({"quote": "매달 30만원"}, {"quote": ""}, {"quote": None}, {"number": 2}, {"number": 9}, {"number": "1"}, {"answer": ""}, {"answer": 5, "quote": ""}):
            with self.subTest(wrong=wrong):
                got = self.ask(**wrong)
                self.assertEqual(got, answer.SEE_CARD if "answer" not in wrong or not wrong.get("quote", "x") else "자료에는 이렇게 적혀 있어요. “세대마다 60,000원 이용권”")
        for raw in ("엉뚱한 말", "[1]"):
            self.assertEqual(self.ask(raw=raw), answer.SEE_CARD)

    def test_whether_one_can_get_it_is_never_judged(self):
        got = self.ask("저도 받을 수 있어요?", asks_eligibility=True, answer="네, 받으실 수 있어요.")
        self.assertEqual(got, answer.CANNOT_JUDGE + " 자료에 적힌 대상은 이렇습니다. “생계급여를 받는 세대 중 노인이 있는 세대”")
        self.assertEqual(self.ask("저도 돼요?", number=2, asks_eligibility=True, quote=""), answer.CANNOT_JUDGE + " " + answer.SEE_CARD)      # 복지로의 대상 칸은 검색용 주제다
        self.assertEqual(self.ask("저도 돼요?", number=9, asks_eligibility=True), answer.CANNOT_JUDGE + " " + answer.SEE_CARD)

    def test_closed_benefit_is_said_by_code(self):
        with mock.patch.object(answer.cards, "is_closed", side_effect=lambda it, on: it is VOUCHER), mock.patch.object(answer.cards, "today", return_value=date(2027, 1, 2)):
            self.assertEqual(self.ask(quote="주민센터 방문", answer="주민센터에 가시면 돼요."), answer.CLOSED + " 주민센터에 가시면 돼요.")
            self.assertEqual(self.ask(number=2, quote="매달 200,000원", answer="매달 200,000원이에요."), "매달 200,000원이에요.")
        self.assertIn("[오늘] 2027-01-02", self.sent)

    def test_only_the_benefits_on_the_screen_are_sent(self):
        self.ask()
        for expected in ("1. 에너지바우처", "2. 월세 지원", "대상: 생계급여를 받는", "[사용자의 질문] 얼마나 줘요?"):
            self.assertIn(expected, self.sent)
        self.assertNotIn("주제: 주거", self.sent)
        self.assertEqual(self.options["schema"], answer.SCHEMA)


if __name__ == "__main__":
    unittest.main()
