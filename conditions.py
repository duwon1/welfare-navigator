"""사용자가 말한 조건을 검사하고 혜택 하나와 비교한다. AI를 쓰지 않는다.

비교 결과
- match    혜택이 이 조건을 콕 집어 대상으로 삼는다
- open     누구나 해당하거나 이 조건과 상관없는 혜택이다
- unknown  자료만으로 알 수 없다 (화면에 '확인 필요'로 보여 주고 빼지 않는다)
- mismatch 맞지 않는다 (목록에서 뺀다)
"""
import re

import income
from gov import LOCAL_TYPES, SIDO_ALIASES, SIDO_TYPES

SIDO = set(SIDO_ALIASES.values())
TARGETS = {"me": "나", "parent": "부모님", "child": "자녀", "spouse": "배우자", "family": "가족"}

# 이름 → (정부24 조건 코드, 화면 이름, 코드 묶음)
STATUS = {
    "job_seeking": ("JA0327", "구직 중", "life"),
    "employee": ("JA0326", "직장인", "life"),
    "college": ("JA0320", "대학생", "life"),
    "pre_founder": ("JA1101", "예비창업", "business"),
    "business": ("JA1102", "사업 중", "business"),
    "single_household": ("JA0404", "1인가구", "home"),
    "no_house": ("JA0412", "무주택", "home"),
    "many_children": ("JA0411", "다자녀", "home"),
    "pregnant": ("JA0302", "임신 중", "life"),
    "newborn": ("JA0303", "출산·입양", "life"),
    "disabled": ("JA0328", "장애인", "life"),
    "ill": ("JA0330", "질병·질환", "life"),
    "veteran": ("JA0329", "국가보훈대상", "life"),
    "single_parent": ("JA0403", "한부모·조손", "home"),
    "multicultural": ("JA0401", "다문화", "home"),
    "defector": ("JA0402", "북한이탈주민", "home"),
}
FIELD_LABELS = {"region": "지역", "age": "나이", "household": "가족 수", "earnings": "소득", "income": "소득", **{k: v[1] for k, v in STATUS.items()}}
GROUPS = {
    "life": {"JA0301", "JA0302", "JA0303", "JA0313", "JA0314", "JA0315", "JA0316", "JA0317", "JA0318", "JA0319",
             "JA0320", "JA0322", "JA0326", "JA0327", "JA0328", "JA0329", "JA0330"},
    "home": {"JA0401", "JA0402", "JA0403", "JA0404", "JA0410", "JA0411", "JA0412", "JA0413", "JA0414"},
    "business": {"JA1101", "JA1102", "JA1103"},
}
ANYONE = {"JA0322", "JA0410"}            # '해당사항없음' = 이 묶음의 조건을 따지지 않는 혜택
# 봇이 먼저 물어보는 흔한 조건. 말하지 않았어도 해당할 수 있으니 특정한 사람만의 혜택으로 보지 않는다
COMMON = {STATUS[name][0] for name in ("job_seeking", "employee", "college", "single_household", "no_house", "many_children")}
INCOME_CODES = ["JA0201", "JA0202", "JA0203", "JA0204", "JA0205"]
QUESTION_FIELDS = {"topic", "region", "age", "work", "birth", "single_household", "no_house", "many_children", "household", "earnings"}
MAX_HOUSEHOLD, MAX_EARNINGS, MAX_PERCENT = 20, 100_000, 1000      # 명, 한 달에 만원, 기준 중위소득의 %
MAX_TOPIC, MAX_TERMS, MAX_NAMES, MAX_WORD, MAX_NEED = 100, 3, 5, 20, 300
_CHILD_RE = re.compile(r"양육|어린이집|유치원|아이\s*돌봄|기저귀|분유|아동수당|부모급여")
_BIRTH_RE = re.compile(r"임신|임산부|출산|출생|태어|신생아|육아|보육|영아|아기|산모|난임")


def _is_int(value, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _strings(value) -> list[str]:
    return [v.strip() for v in value if isinstance(v, str) and v.strip()] if isinstance(value, list) else []


def clean_state(raw: object) -> dict:
    """브라우저나 AI가 준 상태에서 쓸 수 있는 값만 남긴다. 틀린 값은 조용히 버린다."""
    raw = raw if isinstance(raw, dict) else {}
    target, region, age, status = (raw.get(k) for k in ("target", "region", "age", "status"))
    region_ok = (isinstance(region, list) and len(region) == 2 and all(isinstance(r, str) for r in region)
                 and region[0] in SIDO)
    age_ok = isinstance(age, list) and len(age) == 2 and all(_is_int(a, 0, 120) for a in age) and age[0] <= age[1]
    topic = raw.get("topic")
    status = {k: v for k, v in status.items() if k in STATUS and isinstance(v, bool)} if isinstance(status, dict) else {}
    household = raw["household"] if _is_int(raw.get("household"), 1, MAX_HOUSEHOLD) else None
    if household:                             # 전에 "혼자 산다"고 한 말과 겹치거나 어긋나지 않게 한다
        status.pop("single_household", None)
    earnings = raw["earnings"] if _is_int(raw.get("earnings"), 0, MAX_EARNINGS) else None
    percent = raw["percent"] if _is_int(raw.get("percent"), 0, MAX_PERCENT) else None      # 비율을 직접 말한 것
    bracket = income.bracket(percent) if percent is not None else raw["income"] if _is_int(raw.get("income"), 1, 5) else None
    if earnings is not None:                  # 금액을 알면 구간은 여기서 계산한 것만 믿는다. 가족 수를 모르면 계산할 수 없지만 0원은 몇 명이든 0%다
        size = household_size({"household": household, "status": status}) or (None if earnings else 1)
        percent = income.percent(size, earnings, income.today()) if size else None
        bracket = income.bracket(percent) if size else None
    return {
        "target": target if isinstance(target, str) and target in TARGETS else "me",
        "region": [region[0], region[1].strip()[:MAX_WORD]] if region_ok else None,
        "age": list(age) if age_ok else None,
        "status": status,
        "household": household,               # 본인까지 함께 사는 사람 수
        "earnings": earnings,                 # 가족 모두의 한 달 소득(만원)
        "income": bracket,                    # 기준 중위소득의 다섯 구간
        "percent": percent,                   # 기준 중위소득의 약 몇 %인지. 금액 버튼으로 고르면 구간만 안다
        "topic": topic.strip()[:MAX_TOPIC] if isinstance(topic, str) else "",
        "terms": [t[:MAX_WORD] for t in _strings(raw.get("terms"))[:MAX_TERMS]],
        "names": [n[:MAX_WORD] for n in _strings(raw.get("names"))[:MAX_NAMES]],
        "need": raw["need"].strip()[:MAX_NEED] if isinstance(raw.get("need"), str) else "",      # 찾는 것을 말한 그대로
        "skipped": [s for s in dict.fromkeys(_strings(raw.get("skipped"))) if s in QUESTION_FIELDS],
        "asked": raw["asked"] if _is_int(raw.get("asked"), 0, 100) else 0,
    }


def household_size(state: dict) -> int | None:
    return state["household"] or (1 if state["status"].get("single_household") else None)


def statuses(state: dict) -> dict[str, bool]:
    """말한 상황. 가족 수를 알면 혼자 사는지도 안다."""
    return {**state["status"], **({"single_household": state["household"] == 1} if state["household"] else {})}


def contradicts(before: dict, after: dict) -> bool:
    """알던 조건을 바꾸거나 지웠는가? 그러면 앞에서 한 말에 옛 조건이 들어 있을 수 있다. 새로 더하거나 더 자세해진 것은 괜찮다.
    화면의 chat.js 에도 같은 규칙이 있다."""
    region, new_region, age, new_age = before["region"], after["region"], before["age"], after["age"]
    return bool(before["target"] != after["target"]
                or (region and (not new_region or region[0] != new_region[0] or (region[1] and region[1] != new_region[1])))
                or (age and (not new_age or new_age[0] < age[0] or new_age[1] > age[1]))
                or any(before[name] is not None and before[name] != after[name] for name in ("household", "earnings", "income"))
                or any(statuses(after).get(name) != yes for name, yes in statuses(before).items()))


def about_child(state: dict) -> bool:
    """아이를 낳거나 키우는 이야기인가? 부모와 아이의 혜택이 섞이므로 이때는 나이로 빼지 않는다."""
    return about_birth(state) or bool(_CHILD_RE.search(" ".join([state["topic"], *state["terms"]])))


def about_birth(state: dict) -> bool:
    """임신이나 출산 이야기인가? 임신 중인지, 출산했는지 물어볼 만하다."""
    return (state["status"].get("pregnant") is True or state["status"].get("newborn") is True
            or bool(_BIRTH_RE.search(" ".join([state["topic"], *state["terms"]]))))


def judge_age(item: dict, state: dict) -> str:
    target = (item.get("cond") or {}).get("age")
    if not target:
        return "unknown"
    low, high = target
    if low <= 1 and high >= 99:
        return "open"
    mine_low, mine_high = state["age"]
    if low <= mine_low and mine_high <= high:
        return "match"
    if mine_high < low or high < mine_low:
        return "unknown" if about_child(state) else "mismatch"
    return "unknown"


def judge_region(item: dict, state: dict) -> str:
    mine_sido, mine_sigungu = state["region"]
    if item["org_type"] not in LOCAL_TYPES | SIDO_TYPES:
        places = item.get("places")
        if not places:
            return "open"
        # 기관 이름으로 짐작한 지역이라 틀릴 수 있다 → 맞지 않아도 빼지 않고 확인 필요로 둔다
        sidos, cities = ({p for p in places if (p in SIDO_ALIASES) is is_sido} for is_sido in (True, False))
        near = ((not sidos or any(SIDO_ALIASES[p] == mine_sido for p in sidos))
                and (not cities or any(mine_sigungu.startswith(p) for p in cities)))
        return "match" if near else "unknown"
    sido, _, sigungu = item["org"].partition(" ")
    if sido != mine_sido:
        return "mismatch"
    if not sigungu:
        return "match"
    if not mine_sigungu:
        return "unknown"
    return "match" if sigungu == mine_sigungu else "mismatch"


def judge_status(item: dict, name: str, answer: bool) -> str:
    flags = set((item.get("cond") or {}).get("flags") or ())
    if not flags:
        return "unknown"
    code, _, group = STATUS[name]
    targets = flags & GROUPS[group]
    if not targets or targets & ANYONE:
        return "open"
    if answer:
        return "match" if code in targets else "unknown"
    return "mismatch" if targets == {code} else "unknown"


def judge_income(item: dict, state: dict) -> str:
    targets = set((item.get("cond") or {}).get("flags") or ()) & set(INCOME_CODES)
    if len(targets) == len(INCOME_CODES):
        return "open"
    if INCOME_CODES[state["income"] - 1] not in targets:
        return "unknown"
    limit, mine = item.get("income_limit"), state["percent"]
    if mine is None:                              # 금액 버튼으로 골라 구간만 안다. 구간 전체가 기준 안에 들 때만 맞다고 한다
        mine = income.STEPS[state["income"] - 1] if state["income"] <= len(income.STEPS) else income.STEPS[-1] + 1
    return "match" if limit is None or mine <= limit else "unknown"


def is_regional(item: dict) -> bool:
    return item["org_type"] in LOCAL_TYPES | SIDO_TYPES or bool(item.get("places"))


def is_for_unmentioned_group(item: dict, state: dict) -> bool:
    """장애인, 농업인처럼 특정한 사람만 받는 혜택인데 사용자가 그렇다고 말하지 않았는가?"""
    flags = set((item.get("cond") or {}).get("flags") or ())
    yes = {STATUS[name][0] for name, answer in statuses(state).items() if answer}
    return any((targets := flags & GROUPS[group]) and not targets & (ANYONE | COMMON | yes) for group in ("life", "home"))


def judge(item: dict, state: dict) -> dict[str, str]:
    """사용자가 말한 조건마다 비교 결과를 돌려준다. 말하지 않은 조건은 넣지 않는다."""
    result = {}
    if state["region"]:
        result["region"] = judge_region(item, state)
    if state["age"]:
        result["age"] = judge_age(item, state)
    if state["income"]:
        result["income"] = judge_income(item, state)
    for name, answer in state["status"].items():
        result[name] = judge_status(item, name, answer)
    if state["household"] and (alone := judge_status(item, "single_household", state["household"] == 1)) != "unknown":      # 짐작한 것이라 모르면 '확인 필요'로 보이지 않는다
        result["single_household"] = alone
    return result
