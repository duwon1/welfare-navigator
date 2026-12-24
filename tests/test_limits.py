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
import gov  # noqa: E402
import limits  # noqa: E402
import privacy  # noqa: E402


def env(**values):
    """제한과 관련된 환경 변수를 지운 뒤 필요한 것만 넣는다."""
    clean = {k: v for k, v in os.environ.items() if k != "AI_DAILY_LIMIT"}
    return mock.patch.dict(os.environ, {**clean, **values}, clear=True)


class Base(unittest.TestCase):
    def setUp(self):
        cache._store.clear()
        limits.reset()
        self.addCleanup(cache._store.clear)
        self.addCleanup(limits.reset)


class DailyLimitTests(Base):
    def test_101st_is_refused(self):
        with env():
            self.assertEqual([limits.take_daily() for _ in range(101)].count(True), 100)

    def test_resets_at_korean_midnight(self):
        before = datetime(2026, 12, 22, 14, 59, tzinfo=timezone.utc)
        after = datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc)
        with env(AI_DAILY_LIMIT="1"):
            self.assertEqual([limits.take_daily(t) for t in (before, before, after)], [True, False, True])


class PrivacyTests(Base):
    def test_resident_numbers_are_masked(self):
        for raw in ("900101-1234567", "9001011234567", "900101 - 1234567"):
            with self.subTest(raw=raw):
                self.assertEqual(privacy.mask(f"제 번호는 {raw} 예요"), "제 번호는 [가린 번호] 예요")

    def test_resident_numbers_in_other_shapes_are_masked(self):
        for text in ("900101–1234567", "900101—1234567", "900101ㅡ1234567", "900101.1234567", "900101_1234567", "900101/1234567", "900101 -\n1234567", "19900101-1234567", "20050101-3234567",
                     "9 0 0 1 0 1 1 2 3 4 5 6 7", "900101 123 4567", "９００１０１－１２３４５６７"):
            with self.subTest(text=text):
                self.assertEqual(privacy.mask(f"저는 {text} 입니다"), "저는 [가린 번호] 입니다")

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
        with env(), mock.patch.object(chatbot, "_gov", gov.GovIndex([], "2026-12-22")), \
                mock.patch.object(chatbot.llm, "chat", side_effect=chatbot.llm.LLMUnavailable("x")) as chat:
            chatbot.turn({"message": "아기가 태어났어요 900101-1234567", "state": {"topic": "900101-1234567", "need": "900101-1234567"}})
        chat.assert_called()
        self.assertNotIn("1234567", str(chat.call_args_list))
        item = {"id": "1", "name": "월세 지원", "summary": "월세", "target": "", "benefit": "월세", "how_to_apply": "", "deadline": "", "org": "국토교통부",
                "org_type": "중앙행정기관", "category": "", "user_type": "", "support_type": "현금", "phone": "", "link": "", "views": 0, "cond": None}
        with env(), mock.patch.object(chatbot, "_gov", gov.GovIndex([item], "2026-12-22")), \
                mock.patch.object(chatbot.llm, "chat", side_effect=chatbot.llm.LLMUnavailable("x")) as chat:      # 버튼: 처음에 한 말을 다시 보낸다
            chatbot.turn({"state": {"topic": "월세", "need": "월세가 부담돼요 900101-1234567"}})
        self.assertIn("월세가 부담돼요", str(chat.call_args_list))
        self.assertNotIn("1234567", str(chat.call_args_list))


if __name__ == "__main__":
    unittest.main()
