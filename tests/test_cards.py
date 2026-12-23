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
            ("장려금 0.5억원 지급", ("지원 금액", "5,000만원")),
            ("사업화 자금 최대 1억원 지원", ("최대", "1억원")),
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

    def test_period_next_to_the_amount_is_shown_or_hides_it(self):
        for benefit, expected in (("1일 96,960원 지원", ("1일", "96,960원")), ("분기별 10만원 지급", ("분기별", "10만원")),
                                  ("매학기 최대 100만원 지원", ("매학기 최대", "100만원")), ("학기당 최대 50만원 지원", ("학기당 최대", "50만원"))):
            with self.subTest(benefit=benefit):
                self.assertEqual(self.amount(benefit), expected)
        for benefit in ("매월 말일에 10만원 지급", "10만원씩 매월 지급", "분기마다 신청하면 10만원", "격월로 5만원 수당 지급", "50,000원(월) 지급"):
            with self.subTest(benefit=benefit):
                self.assertIsNone(self.amount(benefit))

    def test_monthly_money_written_apart_is_called_monthly(self):
        for benefit, expected in (("4.19혁명공로수당 월 지급액 : 501,000 원", ("월", "501,000원")), ("양육보조금 100천원(인/월) 지원", ("월", "10만원")), ("지원금액 : 월 최고 30만원(최대 1년간)", ("월 최대", "30만원")),
                                  ("추가 아동양육비 월/5만원 지급", ("월", "5만원")), ("자립촉진비 : 월정액 1인당 10만원 지급", ("월 1인당", "10만원")), ("장수수당 지급/월(30,000원)", ("월", "3만원")),
                                  ("(금액) 173만원(1인당/월)", ("월", "173만원")), ("난방비 지원 (년 1회, '23.12월12만원 예정)", ("지원 금액", "12만원"))):
            with self.subTest(benefit=benefit):
                self.assertEqual(self.amount(benefit), expected)

    def test_real_amounts_that_misled_are_hidden(self):
        for benefit in ("기준중위소득 150%이하 관내주민 (3인직장건강보험료 251,147원)", "사용대수탁수수료는 1회 10만원으로 소유자가 지급", "구입액의 10% 지원 - 최대 100 ~ 최소 30만원",
                        "어업장비지원[자부담 8,000] 2,000천원 * 8대* 50%", "청년(10) · 기업(10) · 군(30)이 매월 50만원 적립 후 만기 지급", "산후조리 비용 지원 (저소득층 300만원, 일반계층 50만원)",
                        "보훈대상자에게 3만원 및 저소득 보훈대상자 10만원 지원", "의사자 유족에게 2천만원 이하의 특별위로금 지급, 의상자 최고 5백만원까지 지급", "입학지원금 지급(초 30, 중 40, 고 50만원)",
                        "초등학생 50,000 - 중·고등학생 100,000원"):
            with self.subTest(benefit=benefit):
                self.assertIsNone(self.amount(benefit))
        self.assertEqual(self.amount("대상 1,000명에게 월 10만원 지급"), ("월", "10만원"))      # 사람 수는 다른 금액이 아니다

    def test_clear_amounts_stay_next_to_the_new_rules(self):
        for benefit, expected in (("미취업 청년대상 월 50만원 x 최대 6개월 지원", ("월", "50만원")), ("월 13,000원 x 12개월/1인", ("월", "13,000원")), ("초기정착금 : 금 20,000,000원", ("지원 금액", "2,000만원")),
                                  ("반려동물 펫보험 가입비 및 보험료 15만원 지원", ("지원 금액", "15만원")), ("연매출 3억원 이하의 소상공인 카드매출액의 0.4% 지원(최대 30만원)", ("최대", "30만원")),
                                  ("바우처카드 제공 (월 18,000원 적립)", ("월", "18,000원")),
                                  ("지급액 : 30,000원 * 지급방법 : 직권", ("지원 금액", "3만원")), ("귀화허가 신청수수료 1인당 1회 30만원 지급", ("지원 금액", "30만원"))):
            with self.subTest(benefit=benefit):
                self.assertEqual(self.amount(benefit), expected)

    def test_amount_written_in_mixed_units_is_not_cut(self):
        for benefit in ("1회 1천5백만원의 자립정착금 지급", "1동당 최대 2백5십만원", "총 1억 5,000만원 지급", "2만 5천원 지급"):
            with self.subTest(benefit=benefit):
                self.assertIsNone(self.amount(benefit))

    def test_money_that_is_not_what_a_person_gets_is_not_shown(self):
        for benefit in ("❍ 사 업 비 : 250백만원 ❍ 보험료 지원", "○ 지원규모 : 595,484천원 이내", "지역사랑상품권 사용 시 월 30만원 한도 내 10% 환급",
                        "상생가맹점 캐시백(1~5%) 환급(월 최대 30만원)", "상품권 10% 할인 구매(월 60만원)", "자연재해로 상해 사망한 경우 1,000만원",
                        "대출이자 최대 1.5% 지원(3억원 이내)", "❍ 예 산 액 : 400,000천원", "교복 및 체육복 400,000만원이내", "지구별 국고보조금 15억원 지원",
                        "상금 총 19,000천원 지원", "출생시 100만, 월10만ⅹ20회 - 축하용품 15만원 지원",
                        "연소득 청년 5천만원, 청년 외 6천만원, 신혼부부 7.5천만원 이하인 임차인"):
            with self.subTest(benefit=benefit):
                self.assertIsNone(self.amount(benefit))
        self.assertIsNone(cards.amount(item(name="시민안전보험", benefit="최대 2,000만원 보장")))
        self.assertEqual(self.amount("지역사랑상품권 100만원 지급"), ("지원 금액", "100만원"))

    def test_text_cut_while_collecting_may_hide_another_amount(self):
        self.assertIsNone(self.amount("월 최대 20만원 지원 " + "가" * 300))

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

    def test_benefit_whose_period_is_over_is_marked(self):
        closed = lambda text: cards.make(item(deadline=text), {}, date(2026, 12, 22))["closed"]
        for text in ("2025.6.11 ~ 6.24", "2026.01.01~2026.02.10", "2023-01-16~2023-02-10", "2026. 3. 3. ~ 3. 16.", "2025. 3. ~ 2025. 12.", "2025.11.14.까지",
                     "'26년 3월 중", "’25. 7. 21. ~ '25. 11. 21", "(2026년 2학기) (1차) 2026년 5월 22일~6월 22일 (2차) 2026년 8월 12일~ 9월 9일",
                     "2026. 3. 9.(월) 09:00 ~ 2026. 3. 23.(월) 18:00", "25년 신청기한 : 2025.2.1. ~ 2025.4.30.", "2026.12.21까지", "20250901~20251001", "2025.12.1 ~ 2026.1", "2025.12.1 ~ 1.15",
                     "2025년 1월1일~12월 10일(예산 소진 시 조기 종료)"):
            with self.subTest(text=text):
                self.assertTrue(closed(text))
        for text in ("2025.02.01~2026.12.31", "2026. 1. ~ 12.", "2026.12.22까지", "2026. 4월~", "2026.4.1부터", "2026-02 ~ 예산소진 시까지", "2026년", "공고 시(2027년 중)",
                     "2025.2.1 ~ 2025.3.14(매년 상이함)", "매년 1월 2일 ~ 2월 1일", "상시신청(2025.1.1 시행)", "3월 2일 ~ 3월 31일", "",
                     "매달 15일까지 제출(2026년 기준)", "2026.12.1 ~ 1.15", "2026.12.1 ~ 2027.1", "2026년 2학기", "2026.2.2 선착순(예산 소진시까지)", "20260101~20261231",
                     "장해판정일로부터 3년 이내(2021.2.1. 1년이내에서 3년이내로 확대)", "고용한 날부터 1년 6개월 이내 신청(단, 2026.6.30. 이전에 채용한 경우 12개월 이내)", "'26.6월 출시"):
            with self.subTest(text=text):
                self.assertFalse(closed(text))

    def test_real_periods_that_misled(self):
        closed = lambda **values: cards.make(item(**values), {}, date(2026, 12, 23))["closed"]
        for text in ("2026년 6월 17일 ~ 30일", "2026 4. 20.(월) ~ 11.30. (월) 23시까지", "(1차) '26. 2. 25.(수) ~ 6. 30.(화) / (2차) '26. 8. 10.(월) ~ 11.30.(월) ※1차 발급 후 7. 31.(금)까지",
                     "2026.2.9.~11.30.까지(집중신청기간 : 2.9.~3.31.)", "2025/1/10~2025/12/12(또는 예산 소진 시까지)", "2025. 3. 4. ~ 2026. 6. 30. (예산소진 시까지) / 신청기한: 퇴원일로부터 6개월 이내",
                     "(2026년) 4. 20.~5.4.", "2026년은 신규 대상자 미 모집", "2026년 운영 중단(시설 보수)"):
            with self.subTest(text=text):
                self.assertTrue(closed(deadline=text))
        for text in ("생식세포 채취일로부터 6개월 (2025.1.1. 을 포함하여 그 이후에 생식세포를 채취한 자일 것)", "2026년 8월 중 ~ 컨설팅 수혜 업체 지원 만료 시", "매해 상반기(2월~6월) 신청접수 마감"):
            with self.subTest(text=text):
                self.assertFalse(closed(deadline=text))
        for day, expected in ((date(2026, 12, 23), False), (date(2027, 1, 1), True)):
            self.assertIs(cards.make(item(benefit="22개 시군 대상 사업으로, 2026년 12월 31일 사업종료됨을 알려드립니다."), {}, day)["closed"], expected)

    def test_benefit_closed_to_newcomers_is_marked(self):
        """이름과 기한에서만 본다. 내용에는 '제대군인은 신규 신청 불가'처럼 일부의 이야기도 있다"""
        for field, text in (("deadline", "신규 신청 불가"), ("deadline", "2017년 이후 출생아 신규가입 불가"), ("deadline", "2026년 신규모집 계획 없음"),
                            ("name", "생활안정자금 융자사업(신규신청 폐지)")):
            with self.subTest(text=text):
                self.assertTrue(cards.make(item(**{field: text}), {})["closed"])
        for field, text in (("benefit", "제대군인 신규 신청 불가"), ("deadline", "신규 신청 상시"), ("deadline", "신규 가입자 상시 모집, 제한 없음")):
            with self.subTest(text=text):
                self.assertFalse(cards.make(item(**{field: text}), {})["closed"])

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
