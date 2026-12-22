"""후보를 추리고, AI가 고른 번호와 문장을 검사하는 테스트. AI 응답은 가짜 JSON을 쓴다."""
import json
import sys
import unittest
from pathlib import Path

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


class CandidateTests(unittest.TestCase):
    def test_pool_is_the_first_twenty(self):
        self.assertEqual(picker.candidates(INDEX, HITS), HITS[1:21])

    def test_local_benefits_wait_until_the_place_is_known(self):
        for judged, kept in (({}, False), ({"region": "unknown"}, False), ({"region": "match"}, True)):      # 사는 곳을 모름, 시·도만 앎, 맞음
            local = Hit(0, 100.0, judged)
            with self.subTest(judged=judged):
                self.assertEqual(local in picker.candidates(INDEX, [local, *HITS[1:]]), kept)


class PickTests(unittest.TestCase):
    def pick_raw(self, reply, message="생활비가 걱정이에요", question="", st=None):
        def chat(messages, **kwargs):
            self.sent, self.options = "\n".join(m["content"] for m in messages), kwargs
            return reply, 30, "fake"
        return picker.pick(INDEX, POOL, st or state(), message, 39, question, chat)

    def pick(self, picks, text, **kwargs):
        """picks: 직접 도움이 된다고 답한 번호. (번호, 판단)으로 쓰면 그 판단으로 답한다."""
        rows = [dict(zip(("number", "fit"), p if isinstance(p, tuple) else (p, "직접")), gives="생활비") for p in picks]
        return self.pick_raw(json.dumps({"picks": rows, "text": text}, ensure_ascii=False), **kwargs)

    def test_picks_keep_the_order_and_drop_bad_numbers(self):
        got = self.pick([3, 1, 3, 99, 0, -1, True, "2", 2.0], "골랐어요.")
        self.assertEqual((got.hits, got.text, got.tokens), ([POOL[2], POOL[0]], "골랐어요.", 30))

    def test_at_most_four(self):
        self.assertEqual(self.pick([1, 2, 3, 4, 5], "골랐어요.").hits, POOL[:4])

    def test_only_direct_help_is_kept(self):
        got = self.pick([(1, "비슷"), 2, (3, "비슷"), (4, "몰라"), (5, None)], "골랐어요.")
        self.assertEqual(got.hits, [POOL[1]])
        self.assertEqual(self.pick([(n, "비슷") for n in (1, 2)] + [3, 4, 5, 6], "골랐어요.").hits, POOL[2:6])      # 빼고 남은 것에서 넷을 센다
        none = self.pick([(1, "비슷")], "골랐어요.")
        self.assertEqual((none.hits, none.text), ([], ""))
        self.assertEqual(self.pick([1, (2, "비슷")], f"{NAMES[1]}도 있어요.").text, "")                         # 뺀 혜택은 말하지 않는다

    def test_nothing_fits(self):
        got = self.pick([], "없어요.")
        self.assertEqual((got.hits, got.text), ([], ""))

    def test_unusable_text_is_dropped_but_picks_stay(self):
        for bad in ("받을 수 있습니다.", "매달 20만원이에요.", f"{NAMES[4]}도 있어요.", f"{NAMES[4].replace(' ', '')}도 있어요.", "", None,
                    "받으실 수 있는 혜택을 골라 봤어요.", "지원받으실 수 있을 거예요."):
            with self.subTest(bad=bad):
                got = self.pick([1], bad)
                self.assertEqual((got.hits, got.text), ([POOL[0]], ""))

    def test_numbers_the_user_or_the_code_knows_are_allowed(self):
        text = f"39개 중에서 2개를 골랐어요. {NAMES[0]}부터 보세요."
        self.assertEqual(self.pick([1, 2], text).text, text)
        self.assertEqual(self.pick([1], "월세 50만원이 부담되시는군요.", message="월세 50만원이 부담돼요").text, "월세 50만원이 부담되시는군요.")

    def test_amount_is_not_allowed_just_because_the_age_has_the_same_number(self):
        twenties = state(age=[20, 29])
        for bad in ("매달 20만원씩 드려요.", "20 % 할인해요.", "20개월 동안 지원해요."):
            with self.subTest(bad=bad):
                self.assertEqual(self.pick([1], bad, st=twenties).text, "")
        self.assertEqual(self.pick([1], "20대시군요. 골라 봤어요.", st=twenties).text, "20대시군요. 골라 봤어요.")

    def test_telling_to_check_is_not_a_promise(self):
        text = "받을 수 있는지는 공식 사이트에서 확인해 주세요."
        self.assertEqual(self.pick([1], text).text, text)

    def test_unpicked_name_inside_a_picked_name_is_fine(self):
        index = gov.GovIndex([item(1, name="첫만남이용권 지원"), item(2, name="첫만남이용권")])
        chat = lambda *_, **__: ('{"picks": [{"number": 1, "gives": "", "fit": "직접"}], "text": "첫만남이용권 지원이 있어요."}', 1, "fake")
        self.assertEqual(picker.pick(index, HITS[:2], state(), "", 2, "", chat).text, "첫만남이용권 지원이 있어요.")

    def test_only_the_question_of_the_buttons_is_asked(self):
        for said, expected in (("골랐어요.", "골랐어요.\n무주택이세요?"), ("많이 부담되시죠? 골랐어요.", "많이 부담되시죠? 골랐어요.\n무주택이세요?"),
                               ("골랐어요. 혼자 사세요?", "골랐어요.\n무주택이세요?"), ("혼자 사세요?", "")):
            with self.subTest(said=said):
                self.assertEqual(self.pick([1], said, question="무주택이세요?").text, expected)
        self.assertNotIn("무주택이세요?", self.sent)
        self.assertEqual(self.pick([1], "골랐어요. 혼자 사세요?").text, "골랐어요.")

    def test_unreadable_reply_is_unavailable(self):
        for bad in ("엉뚱한 말", '{"picks": "1", "text": "골랐어요."}', '{"text": "골랐어요."}', "[1]"):
            with self.subTest(bad=bad), self.assertRaises(llm.LLMUnavailable):
                self.pick_raw(bad)

    def test_ai_is_told_what_is_known_and_unknown(self):
        self.pick([1], "골랐어요.")
        for expected in ("사는 곳: 모름", "[사용자의 말] 생활비가 걱정이에요", "[찾는 것] 생활비", f"1. {NAMES[0]} (보건복지부)", "대상: 대상 글"):
            self.assertIn(expected, self.sent)
        self.assertEqual(self.options["schema"], picker.SCHEMA)
        self.pick([1], "골랐어요.", message="", st=state(target="parent", region=["경기도", "부천시"], age=[70, 79], income=1, status={"disabled": True, "no_house": False}))
        for expected in ("대상: 부모님", "사는 곳: 경기도 부천시", "나이: 70~79세", "중위소득 50% 이하", "장애인", "무주택 아님"):
            self.assertIn(expected, self.sent)
        self.assertNotIn("[사용자의 말]", self.sent)

    def test_buttons_still_send_what_the_user_said_first(self):
        said = state(need="집주인이 전세금을 안 돌려줘요")
        self.pick([1], "골랐어요.", message="", st=said)
        self.assertIn("[사용자의 말] 집주인이 전세금을 안 돌려줘요", self.sent)
        for bad in ("월세 50만원을 지원하는 혜택이에요.", "28살이신 분께 도움이 될 거예요."):      # 앞에서 한 말의 숫자는 자료에 있는 숫자가 아니다
            self.assertEqual(self.pick([1], bad, message="", st=state(need="28살인데 월세 50만원이 부담돼요")).text, "")
        self.pick([1], "골랐어요.", message="인천 살아요", st=said)
        self.assertIn("[사용자의 말] 집주인이 전세금을 안 돌려줘요 / 인천 살아요", self.sent)
        self.pick([1], "골랐어요.", message="집주인이 전세금을 안 돌려줘요", st=said)
        self.assertEqual(self.sent.count("집주인이"), 1)

    def test_search_only_target_of_bokjiro_is_not_sent(self):
        index = gov.GovIndex([item(1, source="복지로", target="검색용 주제")])
        self.pick([1], "골랐어요.")
        chat = lambda messages, **_: (self.assertNotIn("검색용 주제", str(messages)), ('{"picks": [{"number": 1, "gives": "", "fit": "직접"}], "text": "골랐어요."}', 1, "fake"))[1]
        self.assertEqual(len(picker.pick(index, HITS[:1], state(), "", 1, "", chat).hits), 1)


if __name__ == "__main__":
    unittest.main()
