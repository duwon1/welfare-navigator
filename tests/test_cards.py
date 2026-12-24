"""혜택 자료를 화면 카드로 바꾸는 테스트."""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cards  # noqa: E402


def item(**values):
    return {"id": "1", "name": "월세 지원", "summary": "월세를 지원합니다", "benefit": "", "target": "", "org": "국토교통부", "category": "주거·자립",
            "support_type": "현금", "how_to_apply": "", "deadline": "", "phone": "", "link": "https://www.gov.kr/1", **values}


class ReadTests(unittest.TestCase):
    """금액과 접수 끝남은 AI가 읽어 둔 값(facts)만 보여 준다"""
    def make(self, on=date(2026, 12, 24), text="", **facts):
        return cards.make(item(benefit=text, deadline=text, facts=facts or None), {}, on)

    def test_amount_comes_from_what_was_read(self):
        amount = {"label": "월 최대", "value": "20만원"}
        self.assertEqual(self.make(amount=amount)["amount"], amount)
        self.assertIsNone(self.make(text="월 최대 20만원 지원")["amount"])      # 코드가 글을 읽지 않는다

    def test_closed_when_the_last_day_passed_or_it_was_stopped(self):
        for facts, expected in (({"last_day": "2026-12-23"}, True), ({"last_day": "2026-12-24"}, False), ({"last_day": ""}, False), ({"last_day": "", "stopped": True}, True), ({}, False)):
            with self.subTest(facts=facts):
                self.assertIs(self.make(**facts)["closed"], expected)
        self.assertFalse(self.make(text="신규 신청 불가. 2025. 1. 1.까지")["closed"])


class TextTests(unittest.TestCase):
    def test_words_of_the_form_become_plain(self):
        for raw, expected in (("기타 온라인신청||방문신청", "온라인, 방문"), ("정부24온라인신청||기타 온라인신청||방문신청||직접입력", "정부24, 온라인, 방문"),
                              ("방문, 우편, E-mail", "방문, 우편, 이메일"), ("방문, 인터넷", "방문, 온라인"), ("직접입력", ""), ("", ""),
                              ("신청불필요", "신청 불필요"), ("주민센터 방문", "주민센터 방문")):
            with self.subTest(raw=raw):
                self.assertEqual(cards.make(item(how_to_apply=raw), {})["how"], expected)
        self.assertEqual([cards.make(item(deadline=d), {})["deadline"] for d in ("상시신청", "접수기관 별 상이", "매년 1월", "")],
                         ["상시", "접수기관마다 다름", "매년 1월", ""])

    def test_contact(self):
        for raw, expected in (("국토교통부/044-201-3640", ("국토교통부", "044-201-3640")), ("가/02-100-2000||나/02-300-4000", ("가", "02-100-2000")),
                              ("129", ("", "129")), ("해당지역 시군구청/0000000000", ("해당지역 시군구청", "")),
                              ("연구소/051)209-0931", ("연구소", "051-209-0931")), ("가 (054) 979-8371", ("가", "054-979-8371")),
                              ("콜센터/1588-0000", ("콜센터", "1588-0000")), ("가/0442013640", ("가", "0442013640")),
                              ("강서구/02-2600-689", ("강서구", "")), ("가/052-7030-", ("가", "")), ("가/032", ("가", "")),       # 자료를 받을 때 끝이 잘린 번호
                              ("읍면동 주민센터", ("읍면동 주민센터", "")), ("", ("", "")),
                              ("관할 주민센터/02-120", ("관할 주민센터", "02-120")), ("경기도/031-120", ("경기도", "031-120")), ("가/02-2600-689||나/02-300-4000", ("나", "02-300-4000")),
                              ("복지과/879-5956", ("복지과 879-5956", ""))):       # 지역번호가 없으면 휴대폰으로 걸 수 없어 글자로만 보인다
            with self.subTest(raw=raw):
                contact = cards.make(item(phone=raw), {})["contact"]
                self.assertEqual((contact["name"], contact["tel"]), expected)

    def test_summary_has_no_bullets_and_is_not_too_long(self):
        self.assertEqual(cards.make(item(summary="○ 월세를\n  지원 ㅇ 보증금 지원"), {})["summary"], "월세를 지원 보증금 지원")
        self.assertEqual(cards.make(item(summary="", benefit="- 월세 지원"), {})["summary"], "월세 지원")
        long = cards.make(item(summary="가나다 " * 80), {})["summary"]
        self.assertTrue(long.endswith("…") and len(long) <= cards.MAX_SUMMARY + 1)

    def test_deadline_is_cut_with_a_mark(self):
        deadline = lambda text: cards.make(item(deadline=text), {})["deadline"]
        self.assertEqual(deadline("○ 1차 : 2월 ○ 2차 : 8월"), "1차 : 2월 2차 : 8월")
        self.assertEqual(deadline("가" * 80), "가" * 80)
        self.assertEqual(deadline("가" * 81), "가" * 80 + "…")

    def test_kind_and_conditions(self):
        kinds = {c: cards.make(item(category=c), {})["kind"] for c in ("주거·자립", "생활안정||임신·출산", "고용·창업", "", "처음 보는 분야")}
        self.assertEqual(kinds, {"주거·자립": "home", "생활안정||임신·출산": "money", "고용·창업": "work", "": "etc", "처음 보는 분야": "etc"})
        card = cards.make(item(), {"region": "match", "age": "unknown", "no_house": "open"})
        self.assertEqual((card["matched"], card["to_check"]), (["지역"], ["나이"]))


if __name__ == "__main__":
    unittest.main()
