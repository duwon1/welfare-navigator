"""가족 수와 월 소득으로 기준 중위소득 비율을 계산하는 테스트. 금액은 보건복지부 표에서 옮겼다."""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import income  # noqa: E402

IN_2026, IN_2027 = date(2026, 12, 23), date(2027, 1, 1)


class IncomeTests(unittest.TestCase):
    def test_percent_follows_the_year_and_family_size(self):
        for household, earnings, on, expected in ((2, 250, IN_2026, 60), (1, 200, IN_2026, 78), (2, 250, IN_2027, 56), (4, 0, IN_2026, 0)):
            with self.subTest(household=household, on=on):
                self.assertEqual(income.percent(household, earnings, on), expected)

    def test_percent_is_rounded_up_so_that_it_agrees_with_the_bracket(self):
        """50.3%를 50%라고 쓰면서 '51~75%'에 넣으면 이상하다"""
        self.assertEqual(income.percent(2, 211, IN_2026), 51)
        self.assertEqual(income.percent(2, 209, IN_2026), 50)

    def test_large_families_add_the_last_difference(self):
        self.assertEqual(income.median(7, IN_2026), 9_515_150)
        self.assertEqual(income.median(8, IN_2026), 9_515_150 + 959_198)
        self.assertEqual(income.median(10, IN_2026), 9_515_150 + 959_198 * 3)

    def test_year_outside_the_table_uses_the_nearest_known_year(self):
        self.assertEqual(income.median(1, date(2025, 5, 1)), 2_564_238)
        self.assertEqual(income.median(1, date(2030, 5, 1)), 2_736_042)

    def test_brackets(self):
        self.assertEqual([income.bracket(p) for p in (0, 1, 50, 51, 75, 76, 100, 101, 200, 201, 900)], [1, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5])

    def test_button_amounts_are_easy_numbers(self):
        self.assertEqual(income.limits(2, IN_2026), [200, 310, 410, 830])
        self.assertEqual(income.limits(1, IN_2026), [120, 190, 250, 510])

    def test_saying_the_amount_on_a_button_gives_the_same_bracket(self):
        for on in (IN_2026, IN_2027):
            for household in range(1, 12):
                said = [income.bracket(income.percent(household, amount, on)) for amount in income.limits(household, on)]
                self.assertEqual(said, [1, 2, 3, 4], (household, on))


if __name__ == "__main__":
    unittest.main()
