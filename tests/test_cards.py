"""혜택 자료를 화면 카드로 바꾸는 테스트."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cards  # noqa: E402


def item(**values):
    return {"id": "1", "name": "월세 지원", "summary": "월세를 지원합니다", "benefit": "", "target": "", "org": "국토교통부", "category": "주거·자립",
            "support_type": "현금", "how_to_apply": "", "deadline": "", "phone": "", "link": "https://www.gov.kr/1", **values}


class AmountTests(unittest.TestCase):
    def amount(self, benefit, support_type="현금"):
        found = cards.amount(item(benefit=benefit, support_type=support_type))
        return found and (found["label"], found["value"])

    def test_single_amount_is_shown_with_its_unit(self):
        for benefit, expected in (
            ("월 최대 20만원 임차료 지원(최대 24개월)", ("월 최대", "20만원")),
            ("○ 1인당 1,000천원 장학금 지급", ("1인당", "100만원")),
            ("이사비용 최대 5백만원 지원", ("최대", "500만원")),
            ("매월 70,000원 지급", ("매월", "7만원")),
            ("명절위로금 12,500원 지급", ("지원 금액", "12,500원")),
            ("장려금 1.5억원 지급", ("지원 금액", "1억 5,000만원")),
            ("월 7만원 지급. 7만원은 계좌로 입금", ("월", "7만원")),
        ):
            with self.subTest(benefit=benefit):
                self.assertEqual(self.amount(benefit), expected)

    def test_other_money_does_not_hide_or_replace_the_amount(self):
        self.assertEqual(self.amount("월 최대 20만원 지원 ㅇ (총사업비) 2,997억원"), ("월 최대", "20만원"))
        self.assertEqual(self.amount("소득 250만원 이하인 사람에게 월 10만원 지급"), ("월", "10만원"))

    def test_unclear_amounts_are_not_shown(self):
        for benefit in ("단독가구 월 30만원, 부부가구 월 50만원", "월 10~20만원 지급", "검사비용 : 25,000원", "택시를 1,200원에 이용",
                        "지원단가 : 1,600만원/개소", "딸기 증진제 40천원 / 병", "소득 250만원 이하", "하루 30,000원(일/인) 지급", "광역시 기준 4인 가구 최대 381,000원",
                        "저소득층 10만원 추가지원", "4인 기준 662,500원 지급", "내용 없음", ""):
            with self.subTest(benefit=benefit):
                self.assertIsNone(self.amount(benefit))

    def test_only_cash_and_vouchers_have_an_amount(self):
        self.assertEqual(self.amount("연 20만원", "이용권"), ("연", "20만원"))
        for kind in ("현금(융자)", "현금(보험)", "현금(감면)", "현물", "기타", None):
            with self.subTest(kind=kind):
                self.assertIsNone(self.amount("최대 100만원 지원", kind))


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
        for raw, expected in (("국토교통부/044-201-3640", ("국토교통부", "044-201-3640")), ("가/02-1-2||나/02-3-4", ("가", "02-1-2")),
                              ("129", ("", "129")), ("해당지역 시군구청/0000000000", ("해당지역 시군구청", "")),
                              ("읍면동 주민센터", ("읍면동 주민센터", "")), ("", ("", ""))):
            with self.subTest(raw=raw):
                contact = cards.make(item(phone=raw), {})["contact"]
                self.assertEqual((contact["name"], contact["tel"]), expected)

    def test_summary_has_no_bullets_and_is_not_too_long(self):
        self.assertEqual(cards.make(item(summary="○ 월세를\n  지원 ㅇ 보증금 지원"), {})["summary"], "월세를 지원 보증금 지원")
        self.assertEqual(cards.make(item(summary="", benefit="- 월세 지원"), {})["summary"], "월세 지원")
        long = cards.make(item(summary="가나다 " * 80), {})["summary"]
        self.assertTrue(long.endswith("…") and len(long) <= cards.MAX_SUMMARY + 1)

    def test_benefit_that_says_it_is_closed_is_marked(self):
        for text in ("※ 2026년도 사업 예산이 조기 소진('26. 9.)되었음을 알려 드립니다", "2025년 대상자 모집 마감", "※ 26년 선착순 마감완료",
                     "2026년 예산소진으로 사업종료", "선착순 접수(현재 접수 마감-예산소진)", "조기 마감되었음을 알려드립니다", "상시 신청(2026년 접수 마감)",
                     "신규자 접수는 중단 되었음을 양해해 주시기 바랍니다", "신규 사업참여 신청 종료"):
            for field in ("benefit", "deadline"):
                with self.subTest(text=text, field=field):
                    self.assertTrue(cards.make(item(**{field: text}), {})["closed"])
        for text in ("예산 조기 소진 시 사업 종료", "상시신청(예산 소진시 당해 사업종료)", "(백신 소진 시 사업 종료)", "예산 소진 시 신청모집 마감", "가정위탁 보호가 조기 종료되었거나",
                     "출생축하금 중단하였으나 2024년부터 다시 지급", "상시 신청 가능하나 예산 소진 시 신청 마감", "매년 12월 31일까지", "",
                     "상시신청, 선착순 마감", "매년 2~9월 (예산 마감 시 종료)", "매달 예산 소진시 지급 중단", "임대차 계약(또는 사업 지원기간) 종료"):
            with self.subTest(text=text):
                self.assertFalse(cards.make(item(benefit=text, deadline=text), {})["closed"])

    def test_kind_and_conditions(self):
        kinds = {c: cards.make(item(category=c), {})["kind"] for c in ("주거·자립", "생활안정||임신·출산", "고용·창업", "", "처음 보는 분야")}
        self.assertEqual(kinds, {"주거·자립": "home", "생활안정||임신·출산": "money", "고용·창업": "work", "": "etc", "처음 보는 분야": "etc"})
        card = cards.make(item(), {"region": "match", "age": "unknown", "no_house": "open"})
        self.assertEqual((card["matched"], card["to_check"]), (["지역"], ["나이"]))


if __name__ == "__main__":
    unittest.main()
