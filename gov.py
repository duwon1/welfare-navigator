"""수집한 공공서비스(혜택)를 합쳐 글자로 찾는다. (BM25, 외부 라이브러리 없음)

- 글자 2개 단위(bigram)로 쪼개 BM25 점수를 매긴다. 조사·어미가 붙어도 어느 정도 맞는다.
- 혜택 글에 더해, AI가 미리 적어 둔 "이 혜택이 필요한 사람이 할 법한 말"에서도 찾는다.
"""
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import facts
from regions import LOCAL_TYPES

DATA_PATH = Path(__file__).parent / "data" / "gov24_services.json"
BOKJIRO_PATH = Path(__file__).parent / "data" / "bokjiro_services.json"
READ_PATH = Path(__file__).parent / "data" / "readings.json"      # AI가 읽어 둔 것 (reader.py)
K1, B = 1.2, 0.75
NAME_WEIGHT = 3          # 이름에 나온 글자는 3배로 센다
MAX_TEXT = 300           # 글자로 찾을 때 쓰는 내용과 대상의 길이. 나머지는 AI가 읽을 때만 쓴다

_WORD = re.compile(r"[0-9A-Za-z가-힣]+")


def _grams(text: str) -> list[str]:
    grams: list[str] = []
    for w in _WORD.findall(text.lower()):
        if len(w) == 1:
            grams.append(w)
        else:
            grams += [w[i:i + 2] for i in range(len(w) - 1)]
    return grams


def cities(items: list[dict]) -> set[tuple[str, str]]:
    """자료에 있는 (시·도, 시·군·구)"""
    return {(sido, sigungu) for sido, _, sigungu in (it["org"].partition(" ") for it in items if it["org_type"] in LOCAL_TYPES) if sigungu}


class GovIndex:
    def __init__(self, items: list[dict], collected_at: str = ""):
        self.items = items
        self.collected_at = collected_at
        self.cities = cities(items)
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.doc_len: list[int] = []
        for idx, it in enumerate(items):
            say = (it.get("facts") or {}).get("say") or []
            text = " ".join([it["name"]] * NAME_WEIGHT + [it["summary"], it["target"][:MAX_TEXT], it["benefit"][:MAX_TEXT], *say])
            counts = Counter(_grams(text))
            self.doc_len.append(sum(counts.values()))
            for g, tf in counts.items():
                self.postings[g].append((idx, tf))
        self.n = len(items)
        self.avgdl = sum(self.doc_len) / max(self.n, 1)
        self.idf = {g: math.log(1 + (self.n - len(p) + 0.5) / (len(p) + 0.5)) for g, p in self.postings.items()}

    def scores(self, query: str) -> dict[int, tuple[float, float]]:
        """혜택 번호 → (내용 점수, 질문 글자 중 일치한 비율). 지역은 조건으로 따로 비교하므로 점수에 넣지 않는다."""
        q_grams = [g for g in dict.fromkeys(_grams(query)) if g in self.idf]
        if not q_grams:
            return {}
        total_idf = sum(self.idf[g] for g in q_grams)

        score: dict[int, float] = defaultdict(float)
        matched: dict[int, float] = defaultdict(float)
        for g in q_grams:
            idf = self.idf[g]
            for idx, tf in self.postings[g]:
                norm = tf + K1 * (1 - B + B * self.doc_len[idx] / self.avgdl)
                score[idx] += idf * tf * (K1 + 1) / norm
                matched[idx] += idf
        return {idx: (s, matched[idx] / total_idf) for idx, s in score.items()}


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def office(it: dict) -> str:
    """기관을 견줄 이름. 중앙부처는 과 이름을 뺀다."""
    return it["org"].split(" ")[0] if it["org_type"] == "중앙행정기관" else _squash(it["org"])


def merge(sources: list[tuple[str, list[dict]]]) -> list[dict]:
    """[(출처, 혜택들)]을 한 목록으로. 이름과 기관이 똑같은 혜택은 앞의 것 하나로 합치고 조회수를 더한다."""
    kept: dict[tuple[str, str], dict] = {}
    for source, items in sources:
        for it in items:
            it.setdefault("source", source)
            first = kept.setdefault((_squash(it["name"]), _squash(it["org"])), it)
            if first is not it:
                first["views"] += it["views"]
    return list(kept.values())


def load_index() -> "GovIndex | None":
    """정부24(공공서비스 API) + 복지로 목록 API 수집본에 AI가 읽어 둔 것을 붙여 색인한다. 수집 파일이 없으면 None.
    AI가 같은 혜택이라고 읽은 것도 하나로 합친다."""
    if not DATA_PATH.exists() and not BOKJIRO_PATH.exists():
        return None
    data = {source: json.loads(path.read_text(encoding="utf-8")) for source, path in (("정부24", DATA_PATH), ("복지로", BOKJIRO_PATH)) if path.exists()}      # 설명이 자세한 정부24를 우선
    date = next(filter(None, (one.get("collected_at", "") for one in data.values())), "")
    items = merge([(source, one["items"]) for source, one in data.items()])
    places = cities(items)
    read = json.loads(READ_PATH.read_text(encoding="utf-8"))["records"] if READ_PATH.exists() else {}
    for it in items:
        it["facts"] = facts.check(it, read.get(it["id"]), places)
    ours, different = {it["id"]: it for it in items if it["source"] == "정부24"}, []
    for it in items:
        twin = ours.get(it["facts"]["same"]) if it["source"] == "복지로" else None
        if twin and office(twin) == office(it):
            twin["views"] += it["views"]
        else:
            different.append(it)
    return GovIndex(different, date)
