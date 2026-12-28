"""공개 문제로 여러 버전을 견주는 평가 코드 테스트 (AI와 인터넷을 부르지 않는다)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "eval")]

import public  # noqa: E402
import public_data  # noqa: E402
import grade  # noqa: E402
import public_grade  # noqa: E402

FAKE = {
    "limits.py": "DEFAULT_DAILY_LIMIT = 1\n",
    "llm.py": "class LLMUnavailable(Exception): pass\ncalls = []\ndef chat(messages, **kwargs):\n    calls.append(messages)\n    if messages == '한도' or len(calls) == 1: raise LLMUnavailable('HTTPError 429')\n    return messages, 1, 'm'\n",
    "chatbot.py": """import llm
card = lambda *ids: [{'id': i, 'name': i, 'org': ''} for i in ids]
SCREENS = {'고름': {'hits': card('a'), 'maybe': card('b', 'c'), 'others': []}, '옛것': {'hits': card('a', 'b'), 'others': []},
           '못 고름': {'hits': [], 'others': card('x', 'y')}, '많음': {'hits': card(*'abcdef'), 'others': []}}
tries = {}
def turn(data):
    q = data['message']
    llm.chat(q)
    tries[q] = tries.get(q, 0) + 1
    if q == '깨짐' and tries[q] < 3: return {'mode': 'unavailable', 'hits': [], 'others': []}
    return {'mode': 'ai', **SCREENS.get(q, {'hits': card('z'), 'others': []})}
""",
}


class PublicTests(unittest.TestCase):
    def folder(self):
        where = tempfile.TemporaryDirectory()
        self.addCleanup(where.cleanup)
        for name, text in FAKE.items():
            Path(where.name, name).write_text(text, encoding="utf-8")
        return where.name

    def test_every_version_is_counted_by_what_its_screen_shows(self):
        """고른 것이 없으면 대신 보여 준 혜택을 센다. 앞의 네 개까지, 답이 깨지면 세 번까지 다시 묻는다"""
        rows = public.run_version(self.folder(), [{"id": str(n), "q": q} for n, q in enumerate(("고름", "옛것", "못 고름", "많음", "깨짐"))], wait=0)
        self.assertEqual({k: [h[0] for h in v["shown"]] for k, v in rows.items()}, {"0": ["a", "b", "c"], "1": ["a", "b"], "2": ["x", "y"], "3": ["a", "b", "c", "d"], "4": ["z"]})
        self.assertEqual([rows[k]["picked"] for k in "0123"], [3, 2, 0, 4])

    def test_the_end_of_the_quota_keeps_what_was_solved(self):
        rows = public.run_version(self.folder(), [{"id": "1", "q": "고름"}, {"id": "2", "q": "한도"}, {"id": "3", "q": "옛것"}], wait=0)
        self.assertEqual(list(rows), ["1"])

    def test_a_question_counts_only_when_every_version_solved_it(self):
        cases = [{"id": str(n), "q": "", "answers": ["a"], "source": "law"} for n in range(25)]
        asked = []

        def run(folder, batch, **kwargs):
            asked.append((folder, len(batch)))
            return {c["id"]: {"shown": [], "picked": 0} for c in batch if not (folder == "new" and int(c["id"]) >= 13)}
        with mock.patch.object(public, "run_version", run), mock.patch.object(public, "save"), mock.patch("builtins.print"):
            results = public.solve({"예전": "old", "지금": "new"}, cases)
        self.assertEqual({k: len(v) for k, v in results["versions"].items()}, {"예전": 15, "지금": 13})
        self.assertEqual(asked, [("old", 5), ("new", 5)] * 3)      # 한도가 끝나면 다음 묶음을 풀지 않는다
        self.assertEqual({k: v["questions"] for k, v in public.score(results["versions"], cases).items()}, {"예전": 13, "지금": 13})

    def test_the_second_day_goes_on_from_where_the_first_stopped(self):
        cases = [{"id": str(n)} for n in range(12)]
        with mock.patch.object(public, "run_version", lambda folder, batch, **kwargs: {c["id"]: {} for c in batch}), mock.patch.object(public, "save"):
            self.assertEqual(list(public.solve({"가": "."}, cases, start=8)["versions"]["가"]), ["8", "9", "10", "11"])

    def test_grading_puts_every_version_on_one_sheet_and_counts_each(self):
        """한 혜택을 여러 버전이 보여 줘도 한 번만 판정하고, 셋 모두 맞다고 한 것만 버전마다 센다"""
        shown = lambda *ids: {"shown": [[i, i, ""] for i in ids], "picked": len(ids)}
        versions = {"가": {"1": shown("a", "b"), "2": shown("c")}, "나": {"1": shown("b", "d"), "2": shown()}, "다": {"1": shown("a"), "2": shown("c"), "3": shown("z")}}
        cases = [{"id": n, "q": "말", "answers": []} for n in "123"]
        merged, asked = public_grade.for_sheets(versions, cases, "2026-12-28")
        self.assertEqual(sorted(grade.shown(merged)), [("1", "a"), ("1", "b"), ("1", "d"), ("2", "c")])      # 모두가 푼 문제만
        self.assertEqual(asked[0]["full"], "말")
        said = {("1", "a"): [True] * 3, ("1", "b"): [True, True, False], ("1", "d"): [True] * 3, ("2", "c"): [True] * 3}
        got = public_grade.count(versions, cases, said)
        self.assertEqual(got["가"], {"questions": 2, "top": (2, 2), "shown": (2, 3), "helped": 2})
        self.assertEqual(got["나"], {"questions": 2, "top": (0, 1), "shown": (1, 2), "helped": 1})

    def test_saved_votes_give_the_same_count(self):
        """저장소에 남긴 판정만으로 점수를 다시 셀 수 있어야 한다"""
        votes = [{"question": "1", "id": "a", "votes": ["맞음"] * 3}, {"question": "1", "id": "b", "votes": ["맞음", "안 맞음", "맞음"]}]
        self.assertEqual(public_grade.from_saved(votes), {("1", "a"): [True] * 3, ("1", "b"): [True, False, True]})

    def test_older_versions_get_the_length_they_used(self):
        """자료를 1,000자까지 받게 된 것은 AI가 글을 미리 읽으면서부터다. 예전 버전에 긴 글을 주면 찾기 결과가 달라진다"""
        self.assertEqual(public_data.cut({"id": "a", "target": "가" * 900, "benefit": "나" * 200, "summary": "다" * 200}), {"id": "a", "target": "가" * 300, "benefit": "나" * 200, "summary": "다" * 200})

    def test_score(self):
        cases = [{"id": "1", "answers": ["a", "a2"], "source": "law"}, {"id": "2", "answers": ["b"], "source": "wqa"}, {"id": "3", "answers": ["c"], "source": "wqa"}]
        shown = lambda *ids: {"shown": [[i, i, ""] for i in ids], "picked": len(ids)}
        got = public.score({"가": {"1": shown("x", "a2"), "2": shown("b"), "3": shown()}}, cases)["가"]
        self.assertEqual(got, {"questions": 3, "found": 2, "first": 1, "shown": 3, "empty": 1})
        self.assertEqual(public.score({"가": {"1": shown("a"), "2": shown("b"), "3": shown()}}, cases, "law")["가"]["found"], 1)


if __name__ == "__main__":
    unittest.main()
