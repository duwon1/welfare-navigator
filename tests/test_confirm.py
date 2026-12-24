"""고른 혜택을 읽고 가장 맞는 것과 함께 살펴볼 것을 가르는 테스트. AI 응답은 가짜 JSON을 쓴다."""
import datetime
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import conditions  # noqa: E402
import confirm  # noqa: E402
import gov  # noqa: E402
import llm  # noqa: E402
from matcher import Hit  # noqa: E402


def item(n, **values):
    return {"id": f"b{n}", "name": f"혜택 {chr(0xAC00 + n)}", "summary": "요약", "target": "대상 글", "benefit": "매달 20만원", "org": "보건복지부",
            "org_type": "중앙행정기관", "deadline": "상시", "views": 0, "source": "정부24", "cond": None, **values}


ITEMS = [item(n) for n in range(6)]                 # 앞의 넷을 고르고, 나머지 둘은 고르지 않은 후보
INDEX = gov.GovIndex(ITEMS)
PICKS = [Hit(n, 100.0 - n, {}) for n in range(4)]
POOL = [*PICKS, Hit(4, 1.0, {}), Hit(5, 1.0, {})]
NAMES = [ITEMS[h.idx]["name"] for h in POOL]


# 점수마다 AI가 적을 법한 두 판단. 점수는 AI가 매기지 않고 코드가 정한다
ANSWERS = {3: ("원한 바로 그것", "말했다"), 2: ("일부이거나 같은 목적", "말했다"), 1: ("일부이거나 같은 목적", "드문 일이다"), 0: ("다른 것", "말했다")}


def row(number, gives, has):
    return {"number": number, "gets": "", "gives": gives, "needs": "", "has": has}


def state(**values):
    return conditions.clean_state({"topic": "생활비", **values})


class ConfirmTests(unittest.TestCase):
    def check_raw(self, reply, message="생활비가 걱정이에요", st=None, index=INDEX, picks=PICKS, pool=POOL, **options):
        def chat(messages, **kwargs):
            self.sent, self.options = "\n".join(m["content"] for m in messages), kwargs
            if isinstance(reply, Exception):
                raise reply
            return reply, 30, "fake"
        return confirm.check(index, picks, pool, st or state(), message, 39, chat, **options)

    def check(self, scores, care="걱정이 크시겠어요.", **kwargs):
        """scores: 후보 번호 순서대로 매긴 점수"""
        rows = [row(n, *ANSWERS[s]) for n, s in enumerate(scores, 1)]
        return self.check_raw(json.dumps({"want": "", "checks": rows, "care": care}, ensure_ascii=False), **kwargs)

    def test_only_sure_ones_go_to_the_top_and_poor_ones_are_dropped(self):
        got = self.check([2, 3, 1, 0])
        self.assertEqual((got.best, got.maybe, got.dropped, got.care, got.tokens, got.done), ([PICKS[1]], [PICKS[0]], PICKS[2:], "걱정이 크시겠어요.", 30, True))

    def test_the_two_judgements_are_put_together_by_a_fixed_table(self):
        """받을 처지가 드문 일이면 한 단계 낮추고, 처지가 아니거나 다른 것을 주면 보이지 않는다"""
        top, maybe, weak, drop = "가장 맞는", "함께", "다른 것이 없을 때만", "버림"
        table = {("원한 바로 그것", "필요 없음"): top, ("원한 바로 그것", "말했다"): top, ("원한 바로 그것", "당연하다"): top, ("원한 바로 그것", "있을 수 있다"): top, ("원한 바로 그것", "드문 일이다"): maybe, ("원한 바로 그것", "아니다"): drop,
                 ("일부이거나 같은 목적", "말했다"): maybe, ("일부이거나 같은 목적", "있을 수 있다"): maybe, ("일부이거나 같은 목적", "드문 일이다"): weak, ("일부이거나 같은 목적", "아니다"): drop,
                 **{("다른 것", has): drop for has in ("필요 없음", "말했다", "당연하다", "있을 수 있다", "드문 일이다", "아니다")}}
        for answer, expected in table.items():
            with self.subTest(answer):
                alone = self.check_raw(json.dumps({"checks": [row(1, *answer)], "care": ""}, ensure_ascii=False), picks=PICKS[:1])
                beside = self.check_raw(json.dumps({"checks": [row(1, *answer), row(2, *ANSWERS[2])], "care": ""}, ensure_ascii=False), picks=PICKS[:2])
                got = top if beside.best else maybe if PICKS[0] in beside.maybe else weak if alone.maybe else drop
                self.assertEqual(got, expected)

    def test_only_one_at_the_top_and_the_rest_are_not_lost(self):
        """실제 Gemini로 재니 첫째는 95%, 둘째는 89%가 맞았다. 둘째부터는 아래 칸의 맨 앞에 둔다"""
        got = self.check([2, 3, 2, 3])
        self.assertEqual((got.best, got.maybe), ([PICKS[1]], [PICKS[3], PICKS[0], PICKS[2]]))

    def test_nothing_sure_leaves_the_top_empty(self):
        got = self.check([2, 1, 2, 0])
        self.assertEqual((got.best, got.maybe), ([], [PICKS[0], PICKS[2]]))

    def test_weak_picks_are_shown_only_when_nothing_else_is_left(self):
        """확인이 엄격해 맞는 혜택까지 1점을 받을 때가 있다. 그래도 고르지 않은 검색 결과보다는 낫다"""
        got = self.check([1, 0, 1, 0])
        self.assertEqual((got.best, got.maybe, got.dropped), ([], [PICKS[0], PICKS[2]], [PICKS[1], PICKS[3]]))
        self.assertEqual(self.check([1, 2, 1, 0]).maybe, [PICKS[1]])

    def test_unchecked_benefits_are_never_called_sure(self):
        """확인하지 못했으면 버리지도, 확실하다고 하지도 않는다"""
        for reply in (llm.LLMUnavailable("한도"), "엉뚱한 말", '{"checks": "3"}', "[1]"):
            with self.subTest(reply=reply):
                got = self.check_raw(reply)
                self.assertEqual((got.best, got.maybe, got.dropped, got.care, got.done), ([], PICKS, [], "", False))
        self.assertEqual((self.check([3]).best, self.check([3]).maybe), (PICKS[:1], PICKS[1:]))      # 점수를 빠뜨린 후보

    def test_strange_answers_count_as_unchecked(self):
        """없는 번호, 목록에 없는 값, 빠진 칸, 같은 번호에 다른 판단"""
        good = ANSWERS[3]
        rows = [row(9, *good), row(True, *good), "x", row(1, *good), row(2, "아주 좋다", "말했다"), {"number": 3, "gives": good[0]}, row(3, ["다른 것"], "말했다"), row(4, *good), row(4, *ANSWERS[0])]
        got = self.check_raw(json.dumps({"checks": rows, "care": "걱정이 크시겠어요."}, ensure_ascii=False))
        self.assertEqual((got.best, got.maybe, got.dropped), (PICKS[:1], PICKS[1:], []))

    def test_the_kind_sentence_holds_no_facts(self):
        """AI는 공감만 쓴다. 혜택 이름, 숫자, 질문은 코드가 붙이므로 들어 있으면 그 문장을 쓰지 않는다"""
        for bad in ("매달 20만원이 나와요.", f"{NAMES[1]}도 있어요.", f"{NAMES[5].replace(' ', '')}를 보세요.", "많이 힘드시죠?", "많이 힘드시죠？", "", None, 5, "가" * (confirm.MAX_CARE + 1)):
            with self.subTest(bad=bad):
                got = self.check([3, 2, 0, 0], bad)
                self.assertEqual((got.best, got.maybe, got.care), ([PICKS[0]], [PICKS[1]], ""))
        self.assertEqual(self.check([3], " 걱정이 크시겠어요. ").care, "걱정이 크시겠어요.")

    def test_ai_reads_the_text_to_the_end(self):
        self.check([3], index=gov.GovIndex([item(0, benefit="가" * 990 + "끝부분", target="나" * 990 + "마지막")]), picks=PICKS[:1], pool=PICKS[:1])
        self.assertTrue("끝부분" in self.sent and "마지막" in self.sent)

    def test_ai_is_told_today_and_the_deadline(self):
        """날짜를 모르면 이미 끝난 사업을 가려낼 수 없다"""
        index = gov.GovIndex([item(0, deadline="2023년 가입자까지")])
        with mock.patch.object(confirm.cards, "today", return_value=datetime.date(2026, 12, 23)):
            self.check([3], index=index, picks=PICKS[:1], pool=PICKS[:1])
        self.assertIn("[오늘] 2026-12-23", self.sent)
        self.assertIn("기한: 2023년 가입자까지", self.sent)

    def test_closed_benefit_never_goes_to_the_top(self):
        """AI가 3점을 주어도 접수가 끝났으면 지금 신청할 수 없다"""
        index = gov.GovIndex([item(0, facts={"last_day": "2026-05-06"}), item(1)])
        with mock.patch.object(confirm.cards, "today", return_value=datetime.date(2026, 12, 23)):
            got = self.check([3, 3], index=index, picks=PICKS[:2], pool=PICKS[:2])
            self.assertEqual((got.best, got.maybe), ([PICKS[1]], [PICKS[0]]))
            self.assertIn("(접수 끝남)", self.sent)
            got = self.check([1, 2], index=index, picks=PICKS[:2], pool=PICKS[:2])
            self.assertEqual(got.dropped, [PICKS[0]])      # 접수가 끝났다고 점수가 오르지는 않는다

    def test_picks_that_were_only_similar_need_two_points(self):
        """"직접"이 하나도 없어 넘어온 것은 1점이거나 확인하지 못했으면 보여 주지 않는다 ('고양이 중성화'에 긴급복지가 나왔다)"""
        got = self.check([1, 1, 2, 0], direct=False)
        self.assertEqual((got.best, got.maybe, got.dropped), ([], [PICKS[2]], [PICKS[0], PICKS[1], PICKS[3]]))
        got = self.check([1, 1, 1, 0], direct=False)
        self.assertEqual((got.best, got.maybe, got.done), ([], [], True))
        got = self.check_raw(llm.LLMUnavailable("한도"), direct=False)
        self.assertEqual((got.best, got.maybe, got.dropped, got.done), ([], [], [], False))      # 읽지 못한 것을 버렸다고 하지도 않는다

    def test_closed_benefit_comes_last_even_when_all_are_poor(self):
        index = gov.GovIndex([item(0, facts={"last_day": "2026-05-06"}), item(1)])
        with mock.patch.object(confirm.cards, "today", return_value=datetime.date(2026, 12, 23)):
            self.assertEqual(self.check([1, 1], index=index, picks=PICKS[:2], pool=PICKS[:2]).maybe, [PICKS[1], PICKS[0]])

    def test_scores_for_numbers_that_do_not_exist_are_not_a_check(self):
        reply = json.dumps({"want": "", "checks": [row(9, *ANSWERS[3])], "care": "걱정이 크시겠어요."}, ensure_ascii=False)
        got = self.check_raw(reply)
        self.assertEqual((got.best, got.maybe, got.done), ([], PICKS, False))

    def test_ai_reads_the_whole_content_of_each_pick(self):
        index = gov.GovIndex([item(0, cond={"age": [65, 120], "flags": []}), item(1, org="경기도 부천시", org_type="시군구"), item(2, source="복지로", target="검색용 주제"), item(3, facts={"area": ["충청남도", "보령시"]})])
        self.check([3, 3, 3, 3], index=index, picks=PICKS[:4], pool=PICKS[:4], st=state(age=[70, 70]))
        for expected in ("[사용자의 말] 생활비가 걱정이에요", "나이: 70세", "내용: 요약 / 매달 20만원", "대상: 대상 글", "65~120세", "보건복지부 (전국)", "경기도 부천시 (이 지역만)", "대상: 자료에 없음", "보건복지부 (이 지역만: 충청남도 보령시)"):
            self.assertIn(expected, self.sent)
        self.assertNotIn("검색용 주제", self.sent)
        self.assertEqual(self.options["schema"], confirm.SCHEMA)
        self.assertNotIn("score", str(confirm.SCHEMA))      # 점수는 AI에게 맡기지 않는다


if __name__ == "__main__":
    unittest.main()
