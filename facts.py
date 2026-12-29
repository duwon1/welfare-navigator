"""AI가 혜택 글을 읽고 적어 둔 값(reader.py)을 검사해 쓸 수 있는 것만 남긴다.

뜻은 보지 않는다. 옮겨 적은 글이 원문에 있는지, 숫자가 그 글에 있는지, 지역이 목록에 있는지만 본다.
같은 값에는 늘 같은 결과가 나온다. 쓸 수 없는 값은 비워 두고, 비어 있으면 화면에 보이지 않을 뿐 혜택을 빼지 않는다.
"""
import re
from datetime import date

from regions import SIDO_ALIASES

GETS = "받는 돈"
PER = {"1회": "", "월": "월", "분기": "분기마다", "반기": "반기마다", "학기": "학기마다", "연": "연", "일": "하루", "기타": ""}      # AI가 고른 값 → 카드에 적을 말
BASIC_LIMITS = {"생계급여": 32, "의료급여": 40, "주거급여": 48}      # 급여마다 정해진 기준 중위소득의 % (보건복지부)
UNITS = {"": 1, "천": 1_000, "만": 10_000, "십만": 100_000, "백만": 1_000_000, "천만": 10_000_000, "억": 100_000_000}
_MONEY = re.compile(r"(\d[\d,]*(?:\.\d+)?)(천만|백만|십만|억|만|천)?")
MAX_SAY, MAX_WORDS = 5, 20
MIN_QUOTE = 2              # 한 글자는 어디에나 있어 근거가 되지 않는다


def _squash(text) -> str:
    return re.sub(r"\s+", "", text) if isinstance(text, str) else ""


def source(item: dict) -> str:
    """AI에게 보여 준 글. 복지로의 대상 칸은 검색용 주제라 넣지 않는다."""
    target = "" if item.get("source") == "복지로" else item["target"]
    return "\n".join((item["name"], item["org"], item["summary"], target, item["benefit"], item["deadline"]))


def _amounts(quote: str) -> set[int]:
    """옮겨 적은 글에 있는 금액들(원). '1억2천만'처럼 이어 쓴 것은 더한 값도 넣는다."""
    found = [(m.start(), m.end(), round(float(m[1].replace(",", "")) * UNITS[m[2] or ""])) for m in _MONEY.finditer(_squash(quote))]
    return {won for *_, won in found} | {a[2] + b[2] for a, b in zip(found, found[1:]) if a[1] == b[0]}


def _won(won: int) -> str:
    if won % 10_000:
        return f"{won:,}원"
    eok, man = divmod(won // 10_000, 10_000)
    return " ".join(filter(None, [f"{eok}억" if eok else "", f"{man:,}만" if man else ""])) + "원"


def day(value, quote: str) -> str:
    """실제 있는 날이고, 그 해가 글에 있고, 적힌 숫자와 어긋나지 않을 때만 받는다.
    '2026년 상반기'처럼 해 말고 다른 숫자가 없으면 달은 AI가 옮긴 것을 믿는다. '2025-07-14 ~ 예산소진'에는 끝나는 날이 없어 받지 않는다."""
    try:
        last = date.fromisoformat(value)
    except (TypeError, ValueError):
        return ""
    if re.search(r"[~∼～〜]\D*$", quote):
        return ""
    numbers, year = {int(n) for n in re.findall(r"\d+", quote)}, {last.year, last.year % 100}
    with_month = year & numbers and last.month in numbers
    only_year = numbers <= year and (last.year in numbers or f"{last:%y}년" in _squash(quote))      # '매월 26일'의 26은 해가 아니다
    return last.isoformat() if f"{last:%Y%m%d}" in _squash(quote) or with_month or only_year else ""


def _pick(table, value):
    """표에 있는 값이면 그 값, 아니면 None. AI가 모양을 어겨 목록 같은 것을 적어도 멈추지 않는다."""
    return value if isinstance(value, str) and value in table else None


def check(item: dict, record, cities: set[tuple[str, str]]) -> dict:
    record = record if isinstance(record, dict) else {}
    text = _squash(f"{source(item)}\n기한: {item['deadline']}") if record else ""      # AI에게는 기한 앞에 이름표를 붙여 보여 준다 (reader.py). 그것까지 옮겨 적기도 한다
    part = lambda name: value if isinstance(value := record.get(name), dict) else {}
    rows = lambda name: value if isinstance(value := record.get(name), list) else []
    written = lambda given, name="quote": len(quote := _squash(given.get(name))) >= MIN_QUOTE and quote in text

    gets = {}                                     # (금액, 얼마마다) → 이름표. 신청한 사람이 받는 돈이 하나일 때만 보인다
    for row in rows("money"):
        if isinstance(row, dict) and row.get("kind") == GETS:
            won, per = row.get("won"), _pick(PER, row.get("per"))
            ok = type(won) is int and won > 0 and per and written(row) and won in _amounts(row["quote"])
            gets.setdefault((won, per) if ok else None, ok and (" ".join(filter(None, [PER[per], "최대" if row.get("max") is True else ""])) or "지원 금액"))
    amount = next(({"label": label, "value": _won(key[0])} for key, label in gets.items()), None) if len(gets) == 1 and None not in gets and record.get("same_for_all") is True else None

    period, income, area = part("period"), part("income"), part("area")
    limit, over, up_to = None, income.get("over"), income.get("up_to")
    if income.get("for_all") is not True or not written(income):      # 이 기준 없이 받는 길이 있으면 쓰지 않는다
        pass
    elif basis := _pick(BASIC_LIMITS, income.get("basis")):
        limit = [0, BASIC_LIMITS[basis]] if over == up_to == 0 else None
    elif income.get("basis") == "중위소득" and type(over) is int and type(up_to) is int and 0 <= over < up_to:
        limit = [over, up_to] if {str(n) for n in (over, up_to) if n} <= set(re.findall(r"\d+", income["quote"])) else None
    sido, sigungu = SIDO_ALIASES.get(_pick(SIDO_ALIASES, area.get("sido"))), area.get("sigungu")
    known = area.get("only") is True and sido and isinstance(sigungu, str) and (not sigungu or (sido, sigungu) in cities) and written(area)
    say = [w.strip() for w in rows("say") if isinstance(w, str) and 0 < len(w.strip()) <= MAX_WORDS]
    return {"amount": amount,
            "last_day": day(period.get("last_day"), period["quote"]) if written(period) and not written(period, "again") else "",      # 다시 받는다고 적혀 있으면 끝나지 않는다
            "stopped": period.get("stopped") is True and written(period),
            "income": limit,
            "area": [sido, sigungu] if known else None,
            "say": list(dict.fromkeys(say))[:MAX_SAY],
            "same": record["same"] if isinstance(record.get("same"), str) else ""}
