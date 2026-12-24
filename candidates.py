"""AI가 읽고 고를 후보 목록을 만든다. AI를 부르지 않고, 낱말의 뜻도 보지 않는다.

순위로 앞의 몇 개만 자르면 글자가 덜 겹치는 알맞은 혜택이 빠진다. 그래서 두 순서를 합쳐, 정해진 글자 수가 찰 때까지 넣는다.
1. 말한 글자가 걸린 혜택 (matcher.rank)
2. 1번 앞쪽 혜택들에 유난히 자주 나오는 글자가 든 혜택. 자료에서 저절로 계산한다
"""
import math
from collections import Counter

import conditions
import matcher
from gov import _grams
from matcher import Hit

DEEP, LIMIT = 5, 1700                    # 앞의 몇 개를 자세히 보낼지, 목록 전체의 글자 수
MAX_TEXT = 100                           # 자세히 보낼 때 내용과 대상의 길이
WEIGHTS = (1.0, 0.5)                     # 두 순서를 믿는 정도
RANK_SMOOTH = 10                         # 클수록 앞뒤 순위의 차이를 작게 본다
SEEDS, GRAMS, COMMON = 30, 40, 1500      # 함께 나오는 말: 살펴볼 앞쪽 혜택 수, 고를 글자쌍 수, 이보다 흔한 글자쌍은 버린다
OTHER_GROUP, VIEWS = 4.0, 0.4            # 말하지 않은 특정 대상의 혜택은 뒤로, 많이 찾는 혜택은 앞으로
KEEP = 300                               # 2번에서 앞의 몇 개까지 쓸지


def _usable(index, state: dict) -> dict[int, dict]:
    """나이·지역·상황이 어긋나지 않는 혜택과 비교 결과 (전국 것과 내 지역 것만)"""
    found = {}
    for i, it in enumerate(index.items):
        if conditions.is_regional(it) and not (state["region"] and conditions.judge_region(it, state) == "match"):
            continue
        judged = conditions.judge(it, state)
        if "mismatch" not in judged.values():
            found[i] = judged
    return found


def _by_neighbors(index, content: dict[int, float], state: dict, usable: dict) -> list[int]:
    """말한 것이 걸린 앞쪽 혜택(모든 지역)에 함께 나오는 글자쌍으로 다시 찾는다"""
    seeds = sorted(content, key=lambda i: (-content[i], i))[:SEEDS]
    seen: Counter = Counter()
    for i in seeds:
        it = index.items[i]
        seen.update(set(_grams(f"{it['name']} {it['summary']} {it['benefit'][:300]}")) - set(_grams(it["org"])))      # 지역 이름은 뺀다
    value = {}
    for gram, n in seen.items():
        everywhere = len(index.postings[gram])
        if n >= 2 and 5 <= everywhere <= COMMON:
            share = n / len(seeds)
            value[gram] = share * math.log(share * index.n / everywhere)
    best = sorted((g for g in value if value[g] > 0), key=lambda g: (-value[g], g))[:GRAMS]
    scores: Counter = Counter()
    for gram in best:
        for i, tf in index.postings[gram]:
            if i in usable:
                scores[i] += value[gram] / value[best[0]] * index.idf[gram] * tf * 2.2 / (tf + 0.3 + 0.9 * index.doc_len[i] / index.avgdl)      # BM25

    def final(i):
        it = index.items[i]
        return scores[i] + VIEWS * math.log10(1 + it["views"]) - OTHER_GROUP * conditions.is_for_unmentioned_group(it, state)
    return sorted(scores, key=lambda i: (-final(i), i))[:KEEP]


def _row(number: int, item: dict, deep: bool) -> str:
    if not deep:
        return f"{number}. {item['name'].strip()}"
    target = "" if item.get("source") == "복지로" else f" / 대상: {item['target'][:MAX_TEXT]}"      # 복지로의 대상 칸은 검색용 주제라 넘기지 않는다
    return f"{number}. {item['name']} ({item['org']}) 내용: {(item['summary'] or item['benefit'])[:MAX_TEXT]}{target}"


def describe(index, hits: list[Hit]) -> list[str]:
    """AI에게 보낼 줄. 앞의 것은 자세히, 나머지는 이름만"""
    return [_row(n, index.items[h.idx], n <= DEEP) for n, h in enumerate(hits, 1)]


def build(index, ranked: list[Hit], state: dict) -> list[Hit]:
    """ranked: 지금 찾기의 결과. 내가 사는 곳의 것인지 모르는 지역 혜택은 뺀다 (다른 도시의 혜택을 고르지 않게)."""
    usable = _usable(index, state)
    said = [h.idx for h in ranked if h.idx in usable]
    merged: Counter = Counter()
    for weight, found in zip(WEIGHTS, (said, _by_neighbors(index, matcher.content_scores(index, state), state, usable))):
        for rank, i in enumerate(found):
            merged[i] += weight / (RANK_SMOOTH + rank)
    chosen, size = [], 0
    for i in sorted(merged, key=lambda i: (-merged[i], i)):
        size += len(_row(10, index.items[i], len(chosen) < DEEP))
        if size > LIMIT:
            break
        chosen.append(Hit(i, merged[i], usable[i]))
    return chosen
