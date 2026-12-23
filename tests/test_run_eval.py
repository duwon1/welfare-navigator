"""평가 코드가 AI 오류의 종류에 맞게 기다리는지 보는 테스트 (AI는 가짜, 실제로 기다리지 않는다)."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent.parent / "eval")]

import llm  # noqa: E402
import run_eval  # noqa: E402


class PatienceTests(unittest.TestCase):
    def call(self, *replies):
        """AI가 차례로 replies를 낼 때 (결과, 기다린 시간들). 끝까지 실패하면 결과가 None이다."""
        waits = []
        with mock.patch.object(run_eval, "_real_chat", side_effect=list(replies)), mock.patch.object(run_eval, "pause", waits.append), mock.patch("builtins.print"):
            try:
                return run_eval.patient_chat([])[0], waits
            except run_eval.OutOfQuota:
                return None, waits

    def test_busy_server_is_waited_for_longer_than_a_minute_limit(self):
        for error in ("HTTPError 503", "TimeoutError", "HTTPError 500", "URLError"):
            with self.subTest(error=error):
                busy = [llm.LLMUnavailable(error)] * (len(run_eval.WAITS) + 3)
                self.assertEqual(self.call(*busy, ("답", 1, "m"))[0], "답")

    def test_finished_daily_limit_stops_soon(self):
        answer, waits = self.call(*[llm.LLMUnavailable("HTTPError 429")] * 50)
        self.assertEqual((answer, tuple(waits)), (None, run_eval.WAITS))

    def test_busy_server_does_not_wait_forever(self):
        answer, waits = self.call(*[llm.LLMUnavailable("HTTPError 503")] * 100)
        self.assertIsNone(answer)
        self.assertLessEqual(sum(waits), 30 * 60)



class IncomeTests(unittest.TestCase):
    def test_family_size_and_earnings_are_compared_with_the_answer(self):
        reply = {"topic": "월세", "household": {"value": 2, "quote": "둘이"}, "earnings": {"value": [{"amount": 250, "per": "month"}], "quote": "월 250"}}
        with mock.patch.object(run_eval, "patient_chat", return_value=(json.dumps(reply, ensure_ascii=False), 1, "fake")):
            row = run_eval.read_income({"id": "I01", "message": "둘이 살고 월 250 벌어요", "household": 2, "earnings": 250})
            alone = run_eval.read_income({"id": "I02", "message": "월세가 50만원이에요", "household": None, "earnings": None})
        self.assertEqual(row, {"id": "I01", "household": 2, "earnings": 250, "intent": "search", "right": True})
        self.assertEqual((alone["earnings"], alone["right"]), (None, True))      # 근거가 없는 답은 understand 가 버린다

    def test_unreadable_reply_is_not_a_right_answer(self):
        with mock.patch.object(run_eval, "patient_chat", return_value=("{깨진", 1, "fake")):
            self.assertFalse(run_eval.read_income({"id": "I04", "message": "월세가 50만원이에요", "household": None, "earnings": None})["right"])

    def test_a_ratio_is_compared_only_when_the_answer_has_one(self):
        reply = {"topic": "월세", "income": {"value": 80, "quote": "중위소득 80%"}}
        with mock.patch.object(run_eval, "patient_chat", return_value=(json.dumps(reply, ensure_ascii=False), 1, "fake")):
            case = {"id": "I41", "message": "중위소득 80%인데 월세가 부담돼요", "household": None, "earnings": None}
            self.assertEqual([run_eval.read_income({**case, "percent": p})["right"] for p in (80, 75)], [True, False])
            self.assertTrue(run_eval.read_income(case)["right"])

    def test_living_alone_counts_as_one(self):
        reply = {"topic": "없음", "single_household": {"value": True, "quote": "혼자"}}
        with mock.patch.object(run_eval, "patient_chat", return_value=(json.dumps(reply, ensure_ascii=False), 1, "fake")):
            self.assertTrue(run_eval.read_income({"id": "I03", "message": "혼자 살아요", "household": 1, "earnings": None})["right"])


if __name__ == "__main__":
    unittest.main()
