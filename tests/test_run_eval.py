"""평가 코드가 AI 오류의 종류에 맞게 기다리는지 보는 테스트 (AI는 가짜, 실제로 기다리지 않는다)."""
import json
import sys
import unittest
from datetime import date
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


class PartsTests(unittest.TestCase):
    """고친 부분만 다시 재는 시험. 채점이 틀리면 고친 것이 나아졌는지 잘못 알게 된다."""
    def setUp(self):
        import gov
        self.items = [{"id": f"b{n}", "name": f"혜택 {n}", "summary": "", "target": "", "benefit": "", "org": "보건복지부", "org_type": "중앙행정기관", "deadline": "2026년 상반기", "views": 0, "source": "정부24", "cond": None} for n in range(4)]
        for target, value in ((run_eval.chatbot, {"_gov": gov.GovIndex(self.items, "2026-12-28")}), (run_eval, {"save": self.keep})):
            for name, one in value.items():
                patcher = mock.patch.object(target, name, one)
                patcher.start()
                self.addCleanup(patcher.stop)

    def keep(self, results):
        self.saved = json.loads(json.dumps(results))

    def run_parts(self, name, cases, *replies):
        with mock.patch.object(run_eval, "load", return_value=cases), mock.patch("builtins.print") as said, \
             mock.patch.object(run_eval, "patient_chat", side_effect=[(json.dumps(r, ensure_ascii=False), 1, "fake") for r in replies]):
            run_eval.solve_parts([name])
        return said.call_args[0][0]

    def test_closed_exam_counts_misses_and_false_alarms_apart(self):
        cases = [{"id": f"D{n}", "benefit": f"b{n}", "name": f"혜택 {n}", "closed": closed} for n, closed in enumerate((True, True, False, False))] + [{"id": "D9", "benefit": "없어진 혜택", "name": "", "closed": True}]
        said = self.run_parts("closed", cases, {"checks": [{"number": n, "last_day": day, "score": 2} for n, day in enumerate(("2026-06-30", "", "2026-06-30", ""), 1)]})
        self.assertIn("4개", said)
        self.assertIn("놓친 것 ['D1'], 끝나지 않았는데 끝났다고 한 것 ['D2']", said)
        self.assertEqual([r["said"] for r in self.saved["closed"]], ["2026-06-30", "", "2026-06-30", ""])      # 틀린 까닭을 볼 수 있게 AI가 옮긴 날도 남긴다

    def test_closed_exam_asks_every_question_and_uses_the_day_the_answers_were_written(self):
        """네 개씩 묻는다. 정답은 2026-12-28을 오늘로 보고 적은 것이라, 다른 날 풀어도 같은 날로 견준다"""
        cases = [{"id": f"D{n}", "benefit": f"b{n % 4}", "name": "혜택", "closed": False} for n in range(6)]
        rows = lambda count: {"checks": [{"number": n, "last_day": "2026-12-31", "score": 2} for n in range(1, count + 1)]}
        for it in self.items:
            it["deadline"] = "2026. 12. 1. ~ 12. 31."
        import confirm
        with mock.patch.object(confirm.cards, "today", return_value=date(2027, 3, 1)):
            said = self.run_parts("closed", cases, rows(4), rows(2))
        self.assertIn("[기한] 6개. 끝난 것 0개 중 놓친 것 [], 끝나지 않았는데 끝났다고 한 것 []", said)

    def test_the_second_closed_exam_is_graded_the_same_way(self):
        said = self.run_parts("closed2", [{"id": "F1", "benefit": "b0", "name": "혜택 0", "closed": True}], {"checks": [{"number": 1, "last_day": "2026-06-30", "score": 2}]})
        self.assertIn("[기한] 1개. 끝난 것 1개 중 놓친 것 []", said)
        self.assertEqual(list(self.saved)[-1], "closed2")

    def test_unreadable_replies_are_wrong_even_when_nothing_was_expected(self):
        """정답이 처음 상태와 같은 문제는, 읽지 못한 답도 맞은 것처럼 보인다"""
        case = {"id": "E1", "message": "안녕하세요", "before": {}, "asked": None, "expected": {"target": "me", "region": None, "age": None, "status": {}, "income": None}}
        with mock.patch.object(run_eval.llm, "read_json", side_effect=ValueError):
            self.assertIn("맞음 0 / 1", self.run_parts("extraction", [case], {}))
            words = {"id": "N1", "message": "안녕하세요", "asked": None, "shown": False, "known": {"topic": None, "status": {}}, "expected": {"age": None}}
            self.assertIn("맞음 0 / 1", self.run_parts("words", [words], {}))
            closed = [{"id": "D0", "benefit": "b0", "name": "혜택 0", "closed": False}]
            self.assertIn("확인하지 못한 것 ['D0']", self.run_parts("closed", closed, {}))

    def test_closed_exam_runs_on_the_version_before_the_change(self):
        """고치기 전 버전은 코드가 날짜로 안 것만 끝난 것으로 표시한다"""
        import confirm
        old = mock.Mock(spec=["done", "best", "maybe"], done=True)
        with mock.patch.object(confirm, "check", side_effect=lambda index, picks, pool, state, message, total, chat: (chat([]), old)[1]):
            said = self.run_parts("closed", [{"id": "D0", "benefit": "b0", "name": "혜택 0", "closed": True}], {"checks": []})
        self.assertIn("놓친 것 ['D0']", said)

    def test_extraction_treats_one_person_and_living_alone_as_the_same(self):
        case = {"id": "E1", "message": "혼자 살아요", "before": {}, "asked": None, "expected": {"target": "me", "region": None, "age": None, "status": {"single_household": True}, "income": None}}
        said = self.run_parts("extraction", [case], {"household": {"value": 1, "quote": "혼자"}})
        self.assertIn("맞음 1 / 1", said)


if __name__ == "__main__":
    unittest.main()
