"""AI가 고른 번호를 검사하는 테스트. AI 응답은 가짜 JSON을 쓴다."""
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import conditions  # noqa: E402
import gov  # noqa: E402
import llm  # noqa: E402
import picker  # noqa: E402
from matcher import Hit  # noqa: E402


def item(n, **values):
    return {"id": f"b{n}", "name": f"혜택 {chr(0xAC00 + n)}", "summary": "요약", "target": "대상 글", "benefit": "매달 20만원", "org": "보건복지부",
            "org_type": "중앙행정기관", "views": 0, "source": "정부24", "cond": None, **values}


ITEMS = [item(0, name="부천 혜택", org="경기도 부천시", org_type="시군구"), *(item(n) for n in range(1, 25))]
INDEX = gov.GovIndex(ITEMS)
HITS = [Hit(n, 100.0 - n, {}) for n in range(25)]
POOL = HITS[1:21]
NAMES = [ITEMS[h.idx]["name"] for h in POOL]


def state(**values):
    return conditions.clean_state({"topic": "생활비", **values})


class PickTests(unittest.TestCase):
    def pick_raw(self, reply, message="생활비가 걱정이에요", st=None):
        def chat(messages, **kwargs):
            self.sent, self.options = "\n".join(m["content"] for m in messages), kwargs
            return reply, 30, "fake"
        return picker.pick(INDEX, POOL, st or state(), message, 39, chat)

    def pick(self, picks, **kwargs):
        """picks: 직접 도움이 된다고 답한 번호. (번호, 판단)으로 쓰면 그 판단으로 답한다."""
        rows = [dict(zip(("number", "fit"), p if isinstance(p, tuple) else (p, "직접")), gives="생활비") for p in picks]
        return self.pick_raw(json.dumps({"picks": rows}, ensure_ascii=False), **kwargs)

    def test_picks_keep_the_order_and_drop_bad_numbers(self):
        got = self.pick([3, 1, 3, 99, 0, -1, True, "2", 2.0])
        self.assertEqual((got.hits, got.tokens), ([POOL[2], POOL[0]], 30))

    def test_at_most_four(self):
        self.assertEqual(self.pick([1, 2, 3, 4, 5]).hits, POOL[:4])

    def test_only_direct_help_is_kept(self):
        got = self.pick([(1, "비슷"), 2, (3, "비슷"), (4, "몰라"), (5, None)])
        self.assertEqual(got.hits, [POOL[1]])
        self.assertEqual(self.pick([(n, "비슷") for n in (1, 2)] + [3, 4, 5, 6]).hits, POOL[2:6])      # 빼고 남은 것에서 넷을 센다

    def test_similar_ones_are_passed_on_only_when_nothing_is_direct(self):
        """"세금이 밀려 통장이 막혔어요"에 딱 맞는 제도는 없지만 긴급복지는 도움이 된다. 읽고 확인하는 단계에서 가린다"""
        self.assertEqual(self.pick([(2, "비슷"), (1, "비슷"), (4, "몰라"), (5, None)]).hits, [POOL[1], POOL[0]])
        self.assertEqual([self.pick([(1, fit)]).direct for fit in ("직접", "비슷")], [True, False])

    def test_nothing_fits(self):
        self.assertEqual(self.pick([]).hits, [])

    def test_unreadable_reply_is_unavailable(self):
        for bad in ("엉뚱한 말", '{"picks": "1"}', "{}", "[1]"):
            with self.subTest(bad=bad), self.assertRaises(llm.LLMUnavailable):
                self.pick_raw(bad)

    def test_ai_is_told_what_is_known_and_unknown(self):
        self.pick([1])
        for expected in ("사는 곳: 모름", "[사용자의 말] 생활비가 걱정이에요", "[찾는 것] 생활비", f"1. {NAMES[0]} (보건복지부)", "대상: 대상 글"):
            self.assertIn(expected, self.sent)
        self.assertEqual(self.options["schema"], picker.SCHEMA)
        self.pick([1], message="", st=state(target="parent", region=["경기도", "부천시"], age=[70, 79], income=1, status={"disabled": True, "no_house": False}))
        for expected in ("대상: 부모님", "사는 곳: 경기도 부천시", "나이: 70~79세", "중위소득 50% 이하", "장애인", "무주택 아님"):
            self.assertIn(expected, self.sent)
        self.assertNotIn("[사용자의 말]", self.sent)

    def test_ai_is_told_the_family_size_and_how_much_they_earn(self):
        with mock.patch.object(conditions.income, "today", return_value=date(2026, 12, 23)):
            self.pick([1], st=state(household=2, earnings=250))
        for expected in ("가족 2명", "소득: 기준 중위소득 51~75% (약 60%)"):
            self.assertIn(expected, self.sent)
        self.pick([1], st=state(income=2))
        self.assertNotIn("약", self.sent.split("[아는 조건]")[1].split("\n")[0])

    def test_buttons_still_send_what_the_user_said_first(self):
        said = state(need="집주인이 전세금을 안 돌려줘요")
        self.pick([1], message="", st=said)
        self.assertIn("[사용자의 말] 집주인이 전세금을 안 돌려줘요", self.sent)
        self.pick([1], message="인천 살아요", st=said)
        self.assertIn("[사용자의 말] 집주인이 전세금을 안 돌려줘요 / 인천 살아요", self.sent)
        self.pick([1], message="집주인이 전세금을 안 돌려줘요", st=said)
        self.assertEqual(self.sent.count("집주인이"), 1)

    def test_search_only_target_of_bokjiro_is_not_sent(self):
        index = gov.GovIndex([item(1, source="복지로", target="검색용 주제")])
        self.pick([1])
        chat = lambda messages, **_: (self.assertNotIn("검색용 주제", str(messages)), ('{"picks": [{"number": 1, "gives": "", "fit": "직접"}]}', 1, "fake"))[1]
        self.assertEqual(len(picker.pick(index, HITS[:1], state(), "", 1, chat).hits), 1)


if __name__ == "__main__":
    unittest.main()
