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
import grade  # noqa: E402
import run_eval  # noqa: E402
from test_chatbot import TurnBase, picked, understood  # noqa: E402

CHECK = confirm.check      # 앞 버전 노릇을 한다
CASE = {"id": "P01", "first": "월세가 부담돼요", "facts": {"target": "me", "region": ["경기도", "부천시"], "age": [28, 28], "status": {"no_house": True}, "income": None}}


class CompareTests(TurnBase):
    def solve(self, run, *replies):
        replies = [one for reply in replies for one in (reply if isinstance(reply, list) else [reply])]
        self.asked = []

        def chat(messages, **kwargs):
            self.asked.append(messages[-1]["content"])
            return replies.pop(0)
        with mock.patch.object(run_eval, "patient_chat", chat), mock.patch.object(chatbot.llm, "chat", chat):
            return run(CASE), replies

    def test_ai_is_called_only_for_the_last_screen_and_the_result_is_the_same(self):
        """질문에 답하는 동안의 고르기와 확인은 다음 질문이나 마지막 화면에 쓰이지 않는다"""
        said = understood(topic="월세")
        whole, _ = self.solve(run_eval.run_new, said, *[picked(1, 2, 3, scores=[3, 2, 0])] * 6)
        calls = len(self.asked)
        chatbot.cache._store.clear()
        before = SimpleNamespace(check=CHECK)
        short, left = self.solve(lambda case: compare.solve(case, before), said, picked(1, 2, 3, scores=[3, 2, 0]), picked(1, 2, 3, scores=[2, 3, 2])[1])
        self.assertEqual((short["last"], short["talk"], short["state"]), (whole["last"], whole["talk"], whole["state"]))
        self.assertGreater(len(whole["talk"]), 1)
        self.assertEqual((len(self.asked), left), (4, []))           # 알아듣기, 고르기, 새 확인, 예전 확인
        self.assertGreater(calls, 4)
        self.assertEqual(self.asked[2], self.asked[3])               # 두 확인이 같은 것을 읽는다
        self.assertIn("일부이거나 같은 목적", short["said"])        # 새 확인이 적은 까닭을 남긴다
        self.assertEqual((short["before"]["picked"], short["before"]["best"], short["before"]["hits"][0]), (3, 1, short["last"]["hits"][1]))

    def test_nothing_picked_needs_no_confirmation(self):
        row, left = self.solve(lambda case: compare.solve(case, SimpleNamespace(check=None)), understood(topic="월세"), picked())
        self.assertEqual((row["last"]["picked"], row["before"]["picked"], left), (0, 0, []))

    def test_practice_counts_against_known_answers(self):
        case = {"id": "P01", "first": "월세가 부담돼요", "state": {"topic": "월세"}, "picks": [["y0", True], ["y1", False], ["o0", False]]}
        before = SimpleNamespace(check=CHECK)
        row, _ = self.solve(lambda _: compare.practice(case, before), picked(1, 2, 3, scores=[3, 0, 0])[1], picked(1, 2, 3, scores=[2, 3, 2])[1])
        self.assertEqual(compare.score([row], [case], "after"), {"top": (1, 1), "shown": (1, 1), "situations": (1, 1)})
        self.assertEqual(compare.score([row], [case], "before"), {"top": (0, 1), "shown": (1, 3), "situations": (1, 1)})
        self.assertIn("원한 바로 그것", row["said"])      # AI가 적은 까닭을 남겨야 왜 틀렸는지 볼 수 있다
        alone, left = self.solve(lambda _: compare.practice(case, None), picked(1, 2, 3, scores=[3, 0, 0])[1])
        self.assertEqual((alone["after"], "before" in alone, left), (row["after"], False, []))

    def test_grading_counts_the_version_before_too(self):
        hits = lambda *ids: [[i, i, ""] for i in ids]
        results = {"talks": [{"id": "P01", "last": {"hits": hits("a"), "picked": 1, "best": 1}}], "current": {"P01": hits("b", "a")}, "current_best": {"P01": 1}}
        key = {f"{g}{p}": ({"1": ["P01", "a", False], "2": ["P01", "b", False]} if p == 1 else {}) for g in "ABC" for p in (1, 2)}
        votes = {n: {i: {"v": "맞음" if i == "1" else "안 맞음"} for i in ids} for n, ids in key.items()}
        got = grade.count(results, key, votes)["all"]
        self.assertEqual((got["top"], got["site_top"], got["site"], got["site_situations"]), ((1, 1), (0, 1), (1, 2), (1, 1)))


if __name__ == "__main__":
    import unittest
    unittest.main()
