"""AI가 읽어 둔 값을 검사하는 테스트. 뜻은 보지 않고 원문에 있는지, 목록에 있는지, 셈이 맞는지만 본다."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import facts  # noqa: E402

CITIES = {("경기도", "부천시"), ("인천광역시", "계양구")}
ITEM = {"name": "월세 지원", "org": "인천도시공사", "summary": "월세를 보탭니다", "target": "기준 중위소득 60% 초과 100% 이하인 계양구 주민", "benefit": "월 최대 20만원, 한 번 1억2천만원 융자, 1만5천원",
        "deadline": "2026. 3. 3. ~ 3. 16."}


def money(quote="월 최대 20만원", won=200_000, kind="받는 돈", per="월", most=True):
    return {"quote": quote, "won": won, "kind": kind, "per": per, "max": most}


def check(**record):
    return facts.check(ITEM, {"same_for_all": True, **record}, CITIES)


class FactTests(unittest.TestCase):
    def test_the_one_amount_a_person_gets_is_shown(self):
        self.assertEqual(check(money=[money()])["amount"], {"label": "월 최대", "value": "20만원"})
        for per, most, label in (("월", False, "월"), ("1회", False, "지원 금액"), ("1회", True, "최대"), ("기타", False, "지원 금액"), ("학기", True, "학기마다 최대"), ("일", False, "하루")):
            self.assertEqual(check(money=[money(per=per, most=most)])["amount"]["label"], label)
        self.assertEqual(check(money=[money(), money(), money("1억2천만원 융자", 120_000_000, "빌리는 돈", "1회")])["amount"]["value"], "20만원")      # 같은 금액을 두 번 적은 것은 하나다

    def test_no_amount_when_there_are_several_or_none(self):
        for rows in ([money(), money("1만5천원", 15_000)], [money(), money(per="1회")], [money(kind="단가")], [money(kind="처음 보는 종류")], [], None, "20만원", ["x"]):
            with self.subTest(rows=rows):
                self.assertIsNone(check(money=rows)["amount"])

    def test_no_amount_when_the_ai_says_it_differs_by_person(self):
        for said in (False, None, "true"):
            self.assertIsNone(check(money=[money()], same_for_all=said)["amount"])

    def test_an_amount_must_be_written_in_the_text(self):
        for bad in (money("월 30만원", 300_000), money(won=300_000), money(quote=""), money(quote=None), money(won="200000"), money(won=True), money(per="주마다"), money("0", 0)):
            with self.subTest(bad=bad):
                self.assertIsNone(check(money=[bad])["amount"])
        for quote, won, shown in (("1억2천만원", 120_000_000, "1억 2,000만원"), ("1만5천원", 15_000, "15,000원"), ("월최대 20만원", 200_000, "20만원")):
            self.assertEqual(check(money=[money(quote, won)])["amount"]["value"], shown)

    def test_the_last_day_is_kept_unless_the_text_says_it_comes_again(self):
        """해마다 다시 받는다는 말은 글에 있을 때만 믿는다"""
        period = lambda **v: check(period={"quote": "2026. 3. 3. ~ 3. 16.", "last_day": "2026-03-16", "again": "", "stopped": False, **v})
        self.assertEqual((period()["last_day"], period()["stopped"]), ("2026-03-16", False))
        for made_up in ("매년 접수", "월", None, 5):
            self.assertEqual(period(again=made_up)["last_day"], "2026-03-16")
        for v in ({"again": "월세를 보탭니다"}, {"last_day": "2026-02-30"}, {"last_day": "3월 16일"}, {"last_day": ""}, {"last_day": None}, {"quote": "2025년까지"}, {"last_day": "2025-03-16"}, {"last_day": "2026-05-16"}, {"quote": "3. 3. ~ 3. 16."}):
            with self.subTest(v=v):
                self.assertEqual(period(**v)["last_day"], "")
        for deadline, day in (("’26년 3월 16일까지", "2026-03-16"), ("20260301~20260316", "2026-03-16")):
            self.assertEqual(facts.check({**ITEM, "deadline": deadline}, {"period": {"quote": deadline, "last_day": day, "again": "", "stopped": False}}, CITIES)["last_day"], day)
        self.assertTrue(period(stopped=True)["stopped"])

    def test_a_day_that_no_written_number_contradicts_is_kept(self):
        """'2026년 상반기'에는 달이 숫자로 없다. AI가 6월 30일이라고 옮긴 것을 버리면 끝난 혜택이 끝나지 않은 것처럼 보인다"""
        for text, value, expected in (("2026년 상반기", "2026-06-30", True), ("2025. 상반기", "2025-06-30", True), ("2024년", "2024-12-31", True), ("'26년 접수 마감", "2026-12-31", True),
                                      ("2025-07-14 ~ 예산소진 시까지", "2025-12-31", False), ("2026년 1월부터 예산 소진 시까지", "2026-12-31", False),      # 시작하는 달만 있고 끝은 AI가 짐작한 것이다
                                      ("상반기", "2026-06-30", False), ("매월 26일", "2026-01-26", False), ("전년도 하반기", "2025-12-31", False), ("2025년 상반기", "2026-06-30", False)):
            with self.subTest(text=text):
                self.assertEqual(facts.day(value, text), value if expected else "")

    def test_the_first_day_of_an_open_period_is_not_the_last(self):
        """'~' 뒤에 숫자가 없으면 끝나는 날이 적혀 있지 않은 것이다. 시작하는 날을 옮긴 것을 믿으면 지금 신청할 수 있는 혜택이 끝난 것으로 보인다"""
        for text, value in (("2026.02.02.(월) ~ 예산 소진 시까지", "2026-02-02"), ("2025.01.23.~", "2025-01-23"), ("2026. 4. ∼ 한도 소진", "2026-04-30"), ("20260202~", "2026-02-02")):
            with self.subTest(text=text):
                self.assertEqual(facts.day(value, text), "")
        self.assertEqual(facts.day("2026-11-30", "2026.2.9.~11.30.까지(집중신청기간 : 2.9.~3.31.)"), "2026-11-30")

    def test_a_quote_may_carry_the_label_we_showed(self):
        """AI에게는 '기한: '을 앞에 붙여 보여 준다. 그것까지 옮겼다고 맞는 날짜를 버리지 않는다"""
        period = lambda quote: check(period={"quote": quote, "last_day": "2026-03-16", "again": "", "stopped": False})["last_day"]
        self.assertEqual(period("기한: 2026. 3. 3. ~ 3. 16."), "2026-03-16")
        self.assertEqual(period("마감: 2026. 3. 3. ~ 3. 16."), "")

    def test_stopped_needs_words_in_the_text(self):
        period = lambda **v: check(period={"quote": "2026. 3. 3. ~ 3. 16.", "last_day": "2026-03-16", "again": "", "stopped": False, **v})
        self.assertFalse(period(stopped=True, quote="3")["stopped"])      # 한 글자는 근거가 되지 않는다
        self.assertFalse(period(stopped=True, quote="신규 신청 불가")["stopped"])
        self.assertFalse(period(stopped="true")["stopped"])

    def test_income_limits(self):
        income = lambda **v: check(income={"quote": "중위소득 60% 초과 100% 이하", "basis": "중위소득", "over": 60, "up_to": 100, "for_all": True, **v})["income"]
        self.assertEqual(income(), [60, 100])
        self.assertEqual(income(over=0), [0, 100])
        for v in ({"up_to": 80}, {"up_to": 0}, {"over": 100, "up_to": 60}, {"basis": "다른 기준"}, {"basis": "없음"}, {"basis": "수급자·차상위"}, {"for_all": False}, {"for_all": None}, {"quote": "60% 100%"}, {"up_to": "100"}):
            with self.subTest(v=v):
                self.assertIsNone(income(**v))
        for basis, limit in (("생계급여", 32), ("의료급여", 40), ("주거급여", 48)):      # 급여의 비율은 AI에게 받지 않고 표에서 찾는다
            self.assertEqual(income(basis=basis, over=0, up_to=0), [0, limit])
        self.assertIsNone(income(basis="의료급여", quote="중위소득 60% 초과 100% 이하", over=0, up_to=400))      # 급여만 적는 칸에 %가 있으면 앞뒤가 안 맞는 답이다

    def test_area_must_be_on_the_list(self):
        area = lambda **v: check(area={"quote": "계양구 주민", "only": True, "sido": "인천", "sigungu": "계양구", **v})["area"]
        self.assertEqual(area(), ["인천광역시", "계양구"])
        self.assertEqual(area(sigungu=""), ["인천광역시", ""])
        self.assertEqual(area(quote="인천도시공사")[0], "인천광역시")      # 기관 이름도 근거가 된다
        for v in ({"only": False}, {"sido": "모름"}, {"sigungu": "부천시"}, {"sigungu": "분당구"}, {"quote": "인천 시민"}, {"sigungu": None}):
            with self.subTest(v=v):
                self.assertIsNone(area(**v))

    def test_words_people_would_say(self):
        self.assertEqual(check(say=[" 월세가 부담돼요 ", 3, "", "가" * 40, "방값", "방값", "집세", "자취방", "전세", "보증금"])["say"], ["월세가 부담돼요", "방값", "집세", "자취방", "전세"])
        self.assertEqual(check(say="월세")["say"], [])

    def test_strange_or_missing_records_say_nothing(self):
        for record in ({}, None, [], {"money": 1, "period": 2, "income": 3, "area": 4, "say": 5, "same": 6},
                       {"money": [money(per=["월"])], "period": {"again": ["매년"], "last_day": ["2026"], "quote": "2026"}, "income": {"basis": ["생계급여"], "quote": "60%"}, "area": {"only": True, "sido": ["경기"], "sigungu": ["부천시"], "quote": "주민"}}):
            with self.subTest(record=record):
                self.assertEqual(facts.check(ITEM, record, CITIES), {"amount": None, "last_day": "", "stopped": False, "income": None, "area": None, "say": [], "same": ""})


if __name__ == "__main__":
    unittest.main()
