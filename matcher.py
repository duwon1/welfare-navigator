"""말한 조건에 맞지 않는 혜택을 빼고 순서를 정한다. AI를 쓰지 않는다."""
from dataclasses import dataclass

import conditions
from gov import LOCAL_TYPES, SIDO_TYPES

MIN_SCORE, MIN_COVERAGE = 8.0, 0.5       # 이보다 낮으면 우연히 글자만 겹친 것으로 보고 버린다
FULL_COVERAGE = 0.99                     # '월세'처럼 짧은 말은 점수가 낮아도 모두 맞으면 인정한다
TERM_WEIGHT = 0.5                        # AI가 바꿔 준 말은 사용자가 한 말의 절반만 믿는다
MATCH_BONUS = {"region": 4.0, "age": 2.0}
STATUS_BONUS = 3.0
UNKNOWN_REGION_PENALTY = 4.0             # 지역을 모를 때는 전국 혜택을 먼저 보여 준다


@dataclass(frozen=True)
class Hit:
    idx: int
    score: float
    judged: dict[str, str]


def content_scores(index, state: dict) -> dict[int, float]:
    """찾는 내용과 관련 있는 혜택의 점수. 같은 혜택이 여러 말에 걸리면 가장 높은 점수를 쓴다."""
    best: dict[int, float] = {}
    for text, weight in [(state["topic"], 1.0)] + [(term, TERM_WEIGHT) for term in state["terms"]]:
        for idx, (score, coverage) in index.scores(text).items():
            if coverage >= FULL_COVERAGE or (coverage >= MIN_COVERAGE and score >= MIN_SCORE):
                best[idx] = max(best.get(idx, 0.0), score * weight)
    return best


def rank(index, state: dict, content: dict[int, float] | None = None) -> list[Hit]:
    """후보 전체를 점수순으로 돌려준다. content를 주면 그 혜택들만 다시 줄 세운다."""
    has_topic = bool(state["topic"] or state["terms"])
    if content is None:
        content = content_scores(index, state) if has_topic else dict.fromkeys(range(index.n), 0.0)
    hits = []
    for idx, score in content.items():
        item = index.items[idx]
        judged = conditions.judge(item, state)
        if "mismatch" in judged.values():
            continue
        matches = [name for name, result in judged.items() if result == "match"]
        if not has_topic and not matches:
            continue
        score += sum(MATCH_BONUS.get(name, STATUS_BONUS) for name in matches)
        if not state["region"] and item["org_type"] in LOCAL_TYPES | SIDO_TYPES:
            score -= UNKNOWN_REGION_PENALTY
        score += min(item["views"], 200_000) / 200_000      # 비슷하면 많이 찾는 혜택을 먼저
        hits.append(Hit(idx, score, judged))
    hits.sort(key=lambda h: (-h.score, h.idx))
    return hits
