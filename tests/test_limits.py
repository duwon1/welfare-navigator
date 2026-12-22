"""AI 사용 제한과 개인정보 가리기 테스트 (AI는 가짜로 대체)."""
import os
import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cache  # noqa: E402
import chatbot  # noqa: E402
import limits  # noqa: E402
import privacy  # noqa: E402

PICK_QUESTION = "매달 용돈처럼 나오는 돈 없을까요"   # 키워드로 못 찾아 AI를 두 번 부르는 질문


def env(**values):
    """제한과 관련된 환경 변수를 지운 뒤 필요한 것만 넣는다."""
    clean = {k: v for k, v in os.environ.items() if k not in ("DEMO_CODE", "AI_DAILY_LIMIT")}
    return mock.patch.dict(os.environ, {**clean, **values}, clear=True)


class Base(unittest.TestCase):
    def setUp(self):
        cache._store.clear()
        limits.reset()
        self.addCleanup(cache._store.clear)
        self.addCleanup(limits.reset)


class DemoCodeTests(Base):
    def test_public_visitor_needs_the_code(self):
        with env(DEMO_CODE="abc"):
            self.assertEqual([limits.ai_allowed(c) for c in ("abc", "", "abd", "한글")], [True, False, False, False])

    def test_missing_demo_code_closes_ai(self):
        with env():
            self.assertFalse(limits.ai_allowed(""))
        with env(DEMO_CODE="  "):
            self.assertFalse(limits.ai_allowed("  "))

    def test_local_run_needs_no_code(self):
        with env(), mock.patch.object(limits, "_local", False):
            limits.run_locally()
            self.assertTrue(limits.ai_allowed(""))


class DailyLimitTests(Base):
    def test_51st_is_refused(self):
        with env():
            self.assertEqual([limits.take_daily() for _ in range(51)].count(True), 50)

    def test_resets_at_korean_midnight(self):
        before = datetime(2026, 12, 22, 14, 59, tzinfo=timezone.utc)
        after = datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc)
        with env(AI_DAILY_LIMIT="1"):
            self.assertEqual([limits.take_daily(t) for t in (before, before, after)], [True, False, True])

    def test_one_turn_with_two_ai_calls_counts_once(self):
        replies = iter([("[0]", 50, "m"), ("답변", 100, "m")])
        with env(AI_DAILY_LIMIT="1"), \
             mock.patch.object(chatbot.llm, "chat", side_effect=lambda *a, **k: next(replies)):
            self.assertEqual(chatbot.answer(PICK_QUESTION, [])["mode"], "ai")
            self.assertFalse(limits.take_daily())

    def test_over_limit_still_shows_results(self):
        with env(AI_DAILY_LIMIT="0"), mock.patch.object(chatbot.llm, "chat") as chat:
            result = chatbot.answer("아기가 태어났어요", [])
        self.assertEqual(result["mode"], "search-only")
        self.assertTrue(result["sources"])
        chat.assert_not_called()


class NoAiVisitorTests(Base):
    def test_gets_results_without_ai_and_without_using_the_limit(self):
        with env(AI_DAILY_LIMIT="1"), mock.patch.object(chatbot.llm, "chat") as chat:
            self.assertEqual(chatbot.answer("아기가 태어났어요", [], use_ai=False)["mode"], "search-only")
            self.assertEqual(chatbot.answer(PICK_QUESTION, [], use_ai=False)["mode"], "not-found")
            self.assertTrue(limits.take_daily())
        chat.assert_not_called()

    def test_search_only_answer_is_not_cached_for_ai_user(self):
        with env(), mock.patch.object(chatbot.llm, "chat", return_value=("답변", 100, "m")):
            chatbot.answer("아기가 태어났어요", [], use_ai=False)
            self.assertEqual(chatbot.answer("아기가 태어났어요", [])["mode"], "ai")


class PrivacyTests(Base):
    def test_resident_numbers_are_masked(self):
        for raw in ("900101-1234567", "9001011234567", "900101 - 1234567"):
            with self.subTest(raw=raw):
                self.assertEqual(privacy.mask(f"제 번호는 {raw} 예요"), "제 번호는 [가린 번호] 예요")

    def test_other_numbers_are_kept(self):
        for text in ("010-1234-5678", "월 1234567원", "2026-12-22", "28살", "계좌 90010112345678",
                     "계좌 3333011234567", "월급 250000 3000000", "100000-2000000원"):
            with self.subTest(text=text):
                self.assertEqual(privacy.mask(text), text)

    def test_long_spaces_do_not_hang_the_server(self):
        start = time.perf_counter()
        privacy.mask("123456" + " " * 60000 + "x")
        self.assertLess(time.perf_counter() - start, 0.5)

    def test_ai_never_receives_resident_number(self):
        history = [{"role": "user", "content": "저는 900101-1234567 이에요"}]
        with env(), mock.patch.object(chatbot.llm, "chat", return_value=("답변", 100, "m")) as chat:
            chatbot.answer("아기가 태어났어요 900101-1234567", history)
        chat.assert_called()
        self.assertNotIn("1234567", str(chat.call_args))


if __name__ == "__main__":
    unittest.main()
