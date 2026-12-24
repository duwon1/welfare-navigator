"""확인 단계를 바꾸기 전과 뒤를 견주는 평가 코드 테스트 (AI는 가짜)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "eval"), str(ROOT / "tests")]

import chatbot  # noqa: E402
import compare  # noqa: E402
import confirm  # noqa: E402
import run_eval  # noqa: E402
from test_chatbot import TurnBase, picked  # noqa: E402

CHECK = confirm.check      # 앞 버전 노릇을 한다


class CompareTests(TurnBase):
    def solve(self, run, *replies):
        replies = [one for reply in replies for one in (reply if isinstance(reply, list) else [reply])]
        self.asked = []

        def chat(messages, **kwargs):
            self.asked.append(messages[-1]["content"])
            return replies.pop(0)
        with mock.patch.object(run_eval, "patient_chat", chat), mock.patch.object(chatbot.llm, "chat", chat):
            return run(), replies

    def test_practice_counts_against_known_answers(self):
        case = {"id": "P01", "first": "월세가 부담돼요", "state": {"topic": "월세"}, "picks": [["y0", True], ["y1", False], ["o0", False]]}
        before = SimpleNamespace(check=CHECK)
        row, _ = self.solve(lambda: compare.practice(case, before), picked(1, 2, 3, scores=[3, 0, 0])[1], picked(1, 2, 3, scores=[2, 3, 2])[1])
        self.assertEqual(compare.score([row], [case], "after"), {"top": (1, 1), "shown": (1, 1), "situations": (1, 1)})
        self.assertEqual(compare.score([row], [case], "before"), {"top": (0, 1), "shown": (1, 3), "situations": (1, 1)})
        self.assertIn("원한 바로 그것", row["said"])      # AI가 적은 까닭을 남겨야 왜 틀렸는지 볼 수 있다
        alone, left = self.solve(lambda: compare.practice(case, None), picked(1, 2, 3, scores=[3, 0, 0])[1])
        self.assertEqual((alone["after"], "before" in alone, left), (row["after"], False, []))


if __name__ == "__main__":
    import unittest
    unittest.main()
