"""가족 수와 월 소득으로 기준 중위소득의 몇 %인지 계산한다. AI를 쓰지 않는다.

금액은 보건복지부가 해마다 정한다: https://www.mohw.go.kr/menu.es?mid=a10708010900
여름에 다음 해 금액이 나오면 MEDIAN에 한 줄을 더한다.
"""
from datetime import date, datetime, timedelta, timezone

MEDIAN = {      # 해 → 1명부터 7명까지의 한 달 금액(원)
    2026: (2_564_238, 4_199_292, 5_359_036, 6_494_738, 7_556_719, 8_555_952, 9_515_150),
    2027: (2_736_042, 4_480_645, 5_718_091, 6_929_885, 8_063_019, 9_129_201, 10_152_665),
}
STEPS = (50, 75, 100, 200)      # 혜택 자료가 소득을 나누는 다섯 구간의 경계(%)
MAN = 10_000


def today() -> date:
    return datetime.now(timezone(timedelta(hours=9))).date()      # 한국 날짜


def median(household: int, on: date) -> int:
    """표에 없는 해에는 가장 가까운 해의 금액을 쓴다. 8명부터는 6명과 7명의 차이를 한 명마다 더한다."""
    year = max((y for y in MEDIAN if y <= on.year), default=min(MEDIAN))
    row = MEDIAN[year]
    return row[household - 1] if household <= len(row) else row[-1] + (row[-1] - row[-2]) * (household - len(row))


def percent(household: int, earnings: int, on: date) -> int:
    """earnings: 가족 모두의 한 달 소득(만원). 구간과 어긋나지 않게 올린다 (50.3% → 51%)."""
    return -(-earnings * MAN * 100 // median(household, on))


def bracket(percent: int) -> int:
    """1(50% 이하) 2(51~75%) 3(76~100%) 4(101~200%) 5(200% 초과)"""
    return 1 + sum(percent > step for step in STEPS)


def limits(household: int, on: date) -> list[int]:
    """구간의 경계가 되는 한 달 소득(만원). 버튼에 쓰므로 10만원 단위로 자른다. 올리면 그 금액이 다음 구간에 들어간다."""
    return [median(household, on) * step // (100 * MAN * 10) * 10 for step in STEPS]
