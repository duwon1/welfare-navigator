"""AI가 읽고 고를 후보 목록을 만든다. AI를 부르지 않는다.

순위로 앞의 몇 개만 자르면 글자가 덜 겹치는 알맞은 혜택이 빠진다. 그래서 목록 네 개를 순위로 합쳐, 정해진 글자 수가 찰 때까지 넣는다.
1. 지금 찾기      사용자가 한 말의 글자가 걸린 혜택 (matcher.rank)
2. 낱말표         일상말('난방비')에 이어진 정책말('에너지바우처')이 든 혜택
3. 함께 나오는 말  1번 앞쪽 혜택들에 유난히 자주 나오는 글자가 든 혜택. 낱말표에 없는 말도 자료가 스스로 이어 준다
4. 대표 제도      많이 찾는 전국 제도
여기에 안전망(SAFETY_NET)을 늘 덧붙인다.
"""
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import conditions
import matcher
from gov import _grams, plain_name
from matcher import Hit

DEEP, LIMIT = 5, 1700                    # 앞의 몇 개를 자세히 보낼지, 목록 전체의 글자 수
MAX_TEXT = 100                           # 자세히 보낼 때 내용과 대상의 길이
WEIGHTS = (1.0, 1.0, 0.5, 0.5)           # 네 목록을 믿는 정도 (위의 순서)
RANK_SMOOTH = 10                         # 클수록 앞뒤 순위의 차이를 작게 본다
IN_NAME, IN_TEXT = 3.0, 1.0              # 정책말이 이름에 있으면 본문에 있을 때보다 크게 본다
SAID, GUESSED = 1.0, 0.6                 # 사용자가 한 말로 찾은 줄과 AI가 바꾼 말로 찾은 줄
SEEDS, GRAMS, COMMON = 30, 40, 1500      # 함께 나오는 말: 살펴볼 앞쪽 혜택 수, 고를 글자쌍 수, 이보다 흔한 글자쌍은 버린다
OTHER_GROUP, VIEWS = 4.0, 0.4            # 말하지 않은 특정 대상의 혜택은 뒤로, 많이 찾는 혜택은 앞으로
KEEP, POPULAR = 300, 60                  # 목록마다 앞의 몇 개까지 쓸지, 대표 제도의 수
# 이름에 특정 대상이 드러난 혜택. 그렇다고 말하지 않은 사람의 대표 제도에서 뺀다
RARE = re.compile(r"의사상자|유공자|성실납세|병역명문|원자폭탄|원폭|보훈|참전|북한이탈|새터민|특수임무|고엽제|5\.?18|4\.?19|한센|일본군|납북|이통장|통장|의용소방"
                  r"|장애인|다문화|농업인|어업인|임업인")

# 급한 사정이면 무엇 때문이든 도움이 되는 전국 제도. "세금이 밀려 통장이 막혔어요"처럼 글자가 겹치지 않아도 AI가 볼 수 있게 한다
SAFETY_NET = ("긴급복지 생계지원", "긴급복지 의료지원", "긴급복지 주거지원", "무료 법률상담 서비스(국민)", "무료법률구조", "재난적 의료비 지원 사업", "생계급여",
              "주거급여 (맞춤형 급여)", "의료급여 (의료급여)", "국민취업지원제도", "개인채무조정", "전국민 마음투자 지원", "일상돌봄 서비스")


def _squash(text: str) -> str:
    return re.sub(r"[\W_ㆍ]", "", text).lower()      # ㆍ는 기호가 아니라 한글로 여겨져 따로 적는다


def _program(name: str) -> str:
    """같은 제도인지 견줄 이름. 정부24의 '농식품바우처 지원'이 복지로에는 '농식품바우처'로 실려 있다"""
    return plain_name(_squash(name))


TABLE = [[side.split() for side in line.lower().split("|")]
         for line in (Path(__file__).resolve().parent / "policy_words.txt").read_text(encoding="utf-8").splitlines()
         if "|" in line and not line.startswith("#")]
EVERYDAY = {w for everyday, _ in TABLE for w in everyday}


def _words_in(texts: list[str]) -> set[str]:
    """말마다 따로 찾는다. 이어 붙이면 '주거급여'와 '행복주택' 사이에서 '여행'이 생긴다"""
    return set().union(*(_everyday_words(_squash(text)) for text in texts))


def _everyday_words(said: str) -> set[str]:
    """말 속에 든 일상말. 더 긴 낱말 속에 든 것은 뺀다 ('청소년' 속의 '청소')"""
    spots = [(m.start(), m.end(), w) for w in EVERYDAY if w in said for m in re.finditer(re.escape(w), said)]
    return {w for start, end, w in spots if not any(a <= start and end <= b and b - a > end - start for a, b, _ in spots)}


class _Prepared:
    """혜택 자료를 받을 때 한 번만 계산해 두는 것"""
    def __init__(self, index):
        self.names = [_squash(it["name"]) for it in index.items]
        self.programs = [_program(it["name"]) for it in index.items]
        self.texts = [_squash(it["summary"] + it["benefit"] + it["target"]) for it in index.items]
        self.regional = [conditions.is_regional(it) for it in index.items]
        self.national = sorted((i for i, r in enumerate(self.regional) if not r), key=lambda i: -index.items[i]["views"])
        # 괄호만 다른 이름은 같은 부처의 것이 딱 둘일 때만 같은 제도로 본다. '의료급여 (요양비)'와 '의료급여 (대지급금)'은 다른 제도다
        office = lambda i: index.items[i]["org"].split(" ")[0]
        variants: dict[str, set[str]] = {}
        for i in self.national:
            variants.setdefault(_program(re.sub(r"\(.*?\)", "", index.items[i]["name"])), set()).add(self.programs[i])
        for i in self.national:
            base = _program(re.sub(r"\(.*?\)", "", index.items[i]["name"]))
            if len(variants[base]) == 2 and base in variants[base] and len({office(j) for j in self.national if self.programs[j] in variants[base]}) == 1:
                self.programs[i] = base
        self.best: dict[str, int] = {}               # 같은 제도 가운데 보일 것. 신청 기한과 대상이 적힌 정부24 쪽을 먼저 쓴다
        for i in sorted(self.national, key=lambda i: (index.items[i].get("source") == "복지로", -index.items[i]["views"])):
            self.best.setdefault(self.programs[i], i)


_prepare = lru_cache(maxsize=1)(_Prepared)


def _usable(index, state: dict) -> dict[int, dict]:
    """나이·지역·상황이 어긋나지 않는 혜택과 비교 결과 (전국 것과 내 지역 것만)"""
    found = {}
    for i, it in enumerate(index.items):
        if _prepare(index).regional[i] and not (state["region"] and conditions.judge_region(it, state) == "match"):
            continue
        judged = conditions.judge(it, state)
        if "mismatch" not in judged.values():
            found[i] = judged
    return found


def _ordered(index, scores: dict[int, float], state: dict) -> list[int]:
    def final(i):
        it = index.items[i]
        return scores[i] + VIEWS * math.log10(1 + it["views"]) - OTHER_GROUP * conditions.is_for_unmentioned_group(it, state)
    return sorted(scores, key=lambda i: (-final(i), i))[:KEEP]


def _by_table(index, state: dict, usable: dict) -> list[int]:
    """일상말이 걸린 줄의 정책말이 든 혜택. 드문 낱말일수록 점수가 크다"""
    ready, words = _prepare(index), {}
    for texts, trust in (([state["topic"]], SAID), (state["terms"] + state["names"], GUESSED)):
        said = _words_in(texts)
        for everyday, policy in TABLE:
            if said.intersection(everyday):
                words.update({w: max(trust, words.get(w, 0)) for w in policy})
    scores: Counter = Counter()
    for word, trust in words.items():
        found = [(i, IN_NAME if word in ready.names[i] else IN_TEXT) for i in usable if word in ready.names[i] or word in ready.texts[i]]
        rare = math.log(1 + len(usable) / (1 + len(found)))
        for i, place in found:
            scores[i] += trust * place * rare
    return _ordered(index, scores, state)


def _by_neighbors(index, content: dict[int, float], state: dict, usable: dict) -> list[int]:
    """말한 것이 걸린 앞쪽 혜택(모든 지역)에 함께 나오는 글자쌍으로 다시 찾는다"""
    seeds = sorted(content, key=lambda i: (-content[i], i))[:SEEDS]
    seen: Counter = Counter()
    for i in seeds:
        it = index.items[i]
        seen.update(set(_grams(f"{it['name']} {it['summary']} {it['benefit']}")) - set(_grams(it["org"])))      # 지역 이름은 뺀다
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
    return _ordered(index, scores, state)


def _popular(index, state: dict) -> list[int]:
    """조회수가 높은 전국 제도. 같은 제도의 비슷한 이름은 하나만 넣는다"""
    found, seen = [], set()
    for i in _prepare(index).national:
        it = index.items[i]
        key = re.sub(r"\(.*?\)|\W", "", it["name"])[:8]
        if (key in seen or "mismatch" in conditions.judge(it, state).values()
                or (conditions.is_for_unmentioned_group(it, state) and RARE.search(it["name"]))):
            continue
        seen.add(key)
        found.append(i)
        if len(found) == POPULAR:
            break
    return found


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
    ready, usable = _prepare(index), _usable(index, state)
    said = [h.idx for h in ranked if not ready.regional[h.idx] or h.judged.get("region") == "match"]
    lists = (said, _by_table(index, state, usable), _by_neighbors(index, matcher.content_scores(index, state), state, usable), _popular(index, state))
    merged: Counter = Counter()
    for weight, found in zip(WEIGHTS, lists):
        for rank, i in enumerate(found):
            merged[i] += weight / (RANK_SMOOTH + rank)
    wanted = set(map(_program, SAFETY_NET))
    safety = {name: ready.best[name] for name in wanted if ready.best.get(name) in usable}
    chosen, national = [], set()
    size = sum(len(_row(10, index.items[i], False)) for i in safety.values())      # 안전망의 자리를 먼저 비워 둔다
    for i in sorted(merged, key=lambda i: (-merged[i], i)):
        score = merged[i]
        if not ready.regional[i]:
            program = ready.programs[i]
            if program in national:                      # 정부24와 복지로에 따로 실린 같은 제도는 하나만 보인다
                continue
            i = ready.best[program] if ready.best[program] in usable else i
        size += len(_row(10, index.items[i], len(chosen) < DEEP))
        if size > LIMIT:
            break
        if not ready.regional[i]:
            national.add(ready.programs[i])
        chosen.append(Hit(i, score, usable[i]))
    return chosen + [Hit(i, 0.0, usable[i]) for name, i in safety.items() if name not in national]
