"""AI가 혜택 글을 읽고 적어 둔 값(reader.py)을 검사해 쓸 수 있는 것만 남긴다.

뜻은 보지 않는다. 옮겨 적은 글이 원문에 있는지, 숫자가 그 글에 있는지, 지역이 목록에 있는지만 본다.
같은 값에는 늘 같은 결과가 나온다. 쓸 수 없는 값은 비워 두고, 비어 있으면 화면에 보이지 않을 뿐 혜택을 빼지 않는다.
"""
import re
from datetime import date

from regions import SIDO_ALIASES

GETS = "받는 돈"
PER = {"1회": "", "월": "월", "분기": "분기마다", "반기": "반기마다", "학기": "학기마다", "연": "연", "일": "하루", "기타": ""}      # AI가 고른 값 → 카드에 적을 말
ENDS = ("한 번", "모름")                                        # 마지막 날이 지나면 끝나는 기간. 매년·늘·사람마다는 끝나지 않는다
BASIC_LIMITS = {"생계급여": 32, "의료급여": 40, "주거급여": 48}      # 급여마다 정해진 기준 중위소득의 % (보건복지부)
UNITS = {"": 1, "천": 1_000, "만": 10_000, "십만": 100_000, "백만": 1_000_000, "천만": 10_000_000, "억": 100_000_000}
_MONEY = re.compile(r"(\d[\d,]*(?:\.\d+)?)(천만|백만|십만|억|만|천)?")
MAX_SAY, MAX_WORDS = 5, 20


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


def _day(value) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return ""


def check(item: dict, record, cities: set[tuple[str, str]]) -> dict:
    record = record if isinstance(record, dict) else {}
    text = _squash(source(item))
    part = lambda name: value if isinstance(value := record.get(name), dict) else {}
    written = lambda given: bool(_squash(given.get("quote"))) and _squash(given["quote"]) in text

    gets = {}                                     # 금액 → 이름표. 신청한 사람이 받는 돈이 하나일 때만 보인다
    for row in record["money"] if isinstance(record.get("money"), list) else []:
        if isinstance(row, dict) and row.get("kind") == GETS:
            ok = type(row.get("won")) is int and row.get("per") in PER and written(row) and row["won"] in _amounts(row["quote"])
            label = " ".join(filter(None, [PER[row["per"]], "최대" if row.get("max") is True else ""])) if ok else ""
            gets.setdefault(row["won"] if ok else None, label or "지원 금액")
    amount = next(({"label": label, "value": _won(won)} for won, label in gets.items()), None) if len(gets) == 1 and None not in gets else None

    period, income, area = part("period"), part("income"), part("area")
    limit, over, up_to = None, income.get("over"), income.get("up_to")
    if income.get("basis") in BASIC_LIMITS and written(income):
        limit = [0, BASIC_LIMITS[income["basis"]]]
    elif income.get("basis") == "중위소득" and type(over) is int and type(up_to) is int and 0 <= over < up_to and written(income):
        limit = [over, up_to] if {str(n) for n in (over, up_to) if n} <= set(re.findall(r"\d+", income["quote"])) else None
    sido, sigungu = SIDO_ALIASES.get(area.get("sido")), area.get("sigungu")
    known = area.get("only") is True and sido and (sigungu == "" or (sido, sigungu) in cities) and written(area)
    say = [w.strip() for w in record["say"] if isinstance(w, str) and 0 < len(w.strip()) <= MAX_WORDS] if isinstance(record.get("say"), list) else []
    return {"amount": amount,
            "last_day": _day(period.get("last_day")) if period.get("repeat") in ENDS and written(period) else "",
            "stopped": period.get("stopped") is True and written(period),
            "income": limit,
            "area": [sido, sigungu] if known else None,
            "say": list(dict.fromkeys(say))[:MAX_SAY],
            "same": record["same"] if isinstance(record.get("same"), str) else ""}
