"""다음에 무엇을 물을지 고른다. 대답에 따라 상위 결과가 가장 많이 바뀌는 질문을 뽑는다. AI를 쓰지 않는다."""
from dataclasses import dataclass

import conditions
import income
import matcher

TOP_N = 10               # 상위 몇 개가 바뀌는지 볼 것인가
MIN_CHANGE = 2           # 평균 이만큼도 안 바뀌면 묻지 않는다
MIN_CANDIDATES = 4       # 후보가 이 이하면 더 묻지 않는다
MAX_IN_A_ROW = 3         # 연달아 묻는 최대 횟수
POOL = 500               # 질문을 비교할 때 다시 줄 세우는 혜택 수 (속도)


def _status(name: str, answer: bool, label: str | None = None) -> dict:
    return {"label": label or conditions.STATUS[name][1], "set": {"status": {name: answer}}}


def _yes_no(name: str) -> list[dict]:
    return [_status(name, True, "네"), _status(name, False, "아니요")]


OPTIONS = {
    "topic": [{"label": label, "set": {"topic": label, "terms": terms, "names": [], "need": "", "life": life, "topic_from": ""}} for label, terms, life in (
        ("월세·주거", ["월세", "전세", "임대주택"], ""), ("취업", ["구직", "직업훈련"], ""), ("생활비", ["생계", "생활안정"], ""),
        ("의료비", ["진료비", "치료비"], ""), ("출산·육아", ["출산", "육아", "임신"], "birth"), ("학비", ["장학금", "등록금"], ""),
        ("창업", ["소상공인"], ""))],
    "region": [{"label": alias, "set": {"region": [sido, ""]}} for alias, sido in (
        ("서울", "서울특별시"), ("경기", "경기도"), ("인천", "인천광역시"), ("부산", "부산광역시"), ("대구", "대구광역시"),
        ("대전", "대전광역시"), ("울산", "울산광역시"), ("세종", "세종특별자치시"), ("강원", "강원특별자치도"),
        ("충북", "충청북도"), ("충남", "충청남도"), ("전북", "전북특별자치도"), ("전남·광주", "전남광주통합특별시"),
        ("경북", "경상북도"), ("경남", "경상남도"), ("제주", "제주특별자치도"))],
    "age": [{"label": label, "set": {"age": age}} for label, age in (
        ("10대 이하", [0, 19]), ("20대", [20, 29]), ("30대", [30, 39]), ("40대", [40, 49]), ("50~64세", [50, 64]),
        ("65세 이상", [65, 120]))],
    "work": [_status(name, True) for name in ("job_seeking", "employee", "college", "pre_founder", "business")],
    "birth": [_status("pregnant", True), _status("newborn", True)],
    "single_household": _yes_no("single_household"),
    "no_house": _yes_no("no_house"),
    "many_children": _yes_no("many_children"),
}
# 조건 이름 → 그것을 묻는 질문. 지운 조건은 다시 묻지 않는다
FIELD_OF = {"income": "earnings", **{name: field for field in ("work", "birth") for option in OPTIONS[field] for name in option["set"]["status"]}}
FAMILY = [{"label": f"{n}명", "set": {"household": n}} for n in range(1, 8)]      # 더 많으면 말로 답한다


def _earnings_options(household: int) -> list[dict]:
    """소득 구간을 그 가족 수의 금액으로 바꿔 묻는다. '중위소득'을 몰라도 고를 수 있다."""
    amounts = income.limits(household, income.today())
    labels = [f"{amount:,}만원까지" for amount in amounts] + [f"{amounts[-1]:,}만원 넘게"]
    return [{"label": label, "set": {"income": n}} for n, label in enumerate(labels, 1)]


@dataclass(frozen=True)
class Question:
    field: str
    options: list[dict]
    change: float        # 상위 10개 중 평균 몇 개가 바뀌는지
    candidates: int      # 묻기 전 후보 수


def apply(state: dict, change: dict) -> dict:
    """대답을 상태에 더한 새 상태."""
    return {**state, **change, "status": {**state["status"], **change.get("status", {})}}


def _is_open(field: str, state: dict) -> bool:
    """아직 모르고, 건너뛰지 않았고, 지금 이야기와 관련 있는 질문인가?"""
    if field in state["skipped"]:
        return False
    if field in ("region", "age"):
        return state[field] is None
    if field == "birth" and (state["target"] == "child" or not conditions.about_birth(state)):
        return False
    return not any(name in conditions.statuses(state) for option in OPTIONS[field] for name in option["set"]["status"])


def choose(index, state: dict) -> Question | None:
    ask_family = state["earnings"] and not conditions.household_size(state) and "household" not in state["skipped"]
    if state["asked"] >= MAX_IN_A_ROW and not ask_family:
        return None
    hits = matcher.rank(index, state)
    if not state["topic"] and "topic" not in state["skipped"]:
        return Question("topic", OPTIONS["topic"], TOP_N, len(hits))     # 무엇을 찾는지 모르면 그것부터 묻는다
    if ask_family:
        return Question("household", FAMILY, 0, len(hits))               # 버는 돈만으로는 소득 기준에 맞는지 알 수 없다
    if len(hits) <= MIN_CANDIDATES:
        return None
    content = matcher.content_scores(index, state) if state["topic"] or state["terms"] else {}
    pool = {h.idx: content.get(h.idx, 0.0) for h in hits[:POOL]}
    now = {h.idx for h in hits[:TOP_N]}
    best = None
    for field in OPTIONS:
        if field == "topic" or not _is_open(field, state):
            continue
        changes = []
        for option in OPTIONS[field]:
            after = {h.idx for h in matcher.rank(index, apply(state, option["set"]), pool)[:TOP_N]}
            changes.append(len(now - after))
        change = sum(changes) / len(changes)
        if change >= MIN_CHANGE and (best is None or change > best.change):
            best = Question(field, OPTIONS[field], change, len(hits))
    # 소득은 먼저 묻지 않는다. 가족 수를 말한 사람에게만 다른 질문이 끝난 뒤에 묻는다
    size = conditions.household_size(state)
    if best is None and size and state["earnings"] is None and not state["income"] and "earnings" not in state["skipped"]:
        return Question("earnings", _earnings_options(size), 0, len(hits))
    return best
