"""평가 코드가 AI 오류의 종류에 맞게 기다리는지 보는 테스트 (AI는 가짜, 실제로 기다리지 않는다)."""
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


if __name__ == "__main__":
    unittest.main()
