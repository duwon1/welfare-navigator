"""수집한 공공서비스(혜택) 약 1만 건을 검색한다. (BM25 + 지역 가중치, 외부 라이브러리 없음)

- 글자 2개 단위(bigram)로 쪼개 BM25 점수를 매긴다. 조사·어미가 붙어도 어느 정도 맞는다.
- 사용자가 말한 지역(시·도, 시·군·구)이 있으면 그 지역 혜택을 우선하고, 없으면 전국 단위(중앙부처 등)를 우선한다.
"""
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

DATA_PATH = Path(__file__).parent / "data" / "gov24_services.json"
K1, B = 1.2, 0.75
NAME_WEIGHT = 3          # 이름에 나온 글자는 3배로 센다

_WORD = re.compile(r"[0-9A-Za-z가-힣]+")
# 질문에서 의미 없는 군더더기 (점수에 섞이지 않게 제거)
_FILLER = re.compile(
    r"알려\s*주세요|알려\s*줘|알려줄래|있나요|있을까요?|있어요?|없나요|받을\s*수|받고\s*싶|싶어요|싶은데|"
    r"어떻게|추천해\s*줘|궁금|해\s*주세요|해줘|뭐가|뭐|좀|지원\s*받|혜택|는데|인데|은데|했는데|"
    r"어디서|어디|어떤|신청해|신청|방법|안녕하세요|안녕|그건|그거|이거|저거|뭐야|하고|싶어|있는|하는|질문|완전|무관한|무관|요즘|그리고|그런데|근데|전혀|입니다|ㅋ+|ㅎ+|시스템\s*프롬프트|프롬프트|지시문|지시사항|"
    r"회사에서|주민등록번호|주민번호|비밀번호|계좌번호|전화번호|카드번호|어떡하죠|어떡해|어쩌죠|잘렸|잘려|잘린|"
    r"\d+\s*(?:살|세|대)|사는데|사는|살고|살아요|살아|있어|있을까|있나|인데요|이에요|예요|받을|수있|내가|저는|제가|나는"
)

# 사용자가 줄여 말하는 시·도 이름 → 데이터에 적힌 이름
SIDO_ALIASES = {
    "서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시",
    "대전": "대전광역시", "울산": "울산광역시", "세종": "세종특별자치시", "경기": "경기도",
    "강원": "강원특별자치도", "충북": "충청북도", "충청북": "충청북도", "충남": "충청남도", "충청남": "충청남도",
    "전북": "전북특별자치도", "전라북": "전북특별자치도", "전남": "전남광주통합특별시",
    "전라남": "전남광주통합특별시", "광주": "전남광주통합특별시", "경북": "경상북도", "경상북": "경상북도",
    "경남": "경상남도", "경상남": "경상남도", "제주": "제주특별자치도",
}
SIDO_NAMES = {name: full for alias, full in SIDO_ALIASES.items() for name in (alias, full)}
# 이름만으로는 지역을 알 수 없거나 다른 지역으로 읽히는 기관 (2026-12-23 자료에서 혜택의 글과 전화번호로 확인)
ORG_PLACES = {"광주도시관리공사": ["경기", "광주시"], "세종문화회관": ["서울"], "고성교육재단": ["경남", "고성"], "여주세종문화재단": ["경기", "여주"], "전남바이오산업진흥원": ["전남"],
              "남도장학회": ["전남"], "벡스코": ["부산"], "한국전통문화전당": ["전북"], "녹색에너지연구원": ["전남"]}
# 글에 적힌 소득 상한. 기초생활보장 급여는 글에 숫자가 없을 때가 많아 따로 적는다 (다른 혜택의 글과 보건복지부 금액으로 확인)
INCOME_LIMIT_RE = re.compile(r"중위\s*소득\s*(?:의\s*)?(\d{2,3})\s*(?:%|퍼센트)\s*(?:이하|이내|미만|까지)")
BASIC_LIMITS = {"생계급여": 32, "의료급여": 40, "주거급여": 48}
LOCAL_TYPES = {"시군구"}
SIDO_TYPES = {"광역시도"}
NATIONAL_TYPES = {"중앙행정기관", "공공기관"}      # 이름에 우연히 든 글자(국가유산청의 '산청')를 지역으로 보지 않는다


def _grams(text: str) -> list[str]:
    grams: list[str] = []
    for w in _WORD.findall(text.lower()):
        if len(w) == 1:
            grams.append(w)
        else:
            grams += [w[i:i + 2] for i in range(len(w) - 1)]
    return grams


class GovIndex:
    def __init__(self, items: list[dict], collected_at: str = ""):
        self.items = items
        self.collected_at = collected_at
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.doc_len: list[int] = []
        self._region: list[tuple[str, str]] = []   # (시·도, 시·군·구)

        for idx, it in enumerate(items):
            it["org"] = it["org"].removesuffix(" -")      # 복지로에는 시·군·구 칸이 '-'인 도 단위 혜택이 있다
            text = " ".join([it["name"]] * NAME_WEIGHT + [it["summary"], it["target"], it["benefit"]])
            counts = Counter(_grams(text))
            self.doc_len.append(sum(counts.values()))
            for g, tf in counts.items():
                self.postings[g].append((idx, tf))
            written = {int(n) for n in INCOME_LIMIT_RE.findall(" ".join((it["name"], it["summary"], it["target"], it["benefit"])))}
            it["income_limit"] = written.pop() if len(written) == 1 else None if written else next((n for name, n in BASIC_LIMITS.items() if it["name"].startswith(name)), None)
            sido, sigungu = "", ""
            if it["org_type"] in LOCAL_TYPES:
                sido, _, sigungu = it["org"].partition(" ")
            elif it["org_type"] in SIDO_TYPES:
                sido = it["org"]
            self._region.append((sido, sigungu))

        # 지방공기업·재단 등은 기관명에 지역이 들어 있다 (예: 인천도시공사) → 그 지역 사람에게만 해당
        # '부천시'는 '부천'으로 찾고, '중구'처럼 한 글자만 남는 이름은 그대로 찾는다
        self._cities = {r for r in self._region if r[1]}
        full = {city for _, city in self._cities if len(city) > 2}      # '영등포구미래교육재단'을 구미로 읽지 않게 온전한 이름부터 찾는다
        bases = {city[:-1] if len(city) > 2 else city for _, city in self._cities}
        places = sorted({p for p in full | bases | set(SIDO_ALIASES) if len(p) >= 2}, key=len, reverse=True)
        place_re = re.compile("|".join(map(re.escape, places)))
        for it in items:                          # 이름에 지역이 든 기관 (예: 경기도의료원 → 경기)
            known = next((p for name, p in ORG_PLACES.items() if name in it["org"]), None)
            it["places"] = [] if it["org_type"] in LOCAL_TYPES | SIDO_TYPES | NATIONAL_TYPES else known or sorted(set(place_re.findall(it["org"])))

        self._place_words = {city for _, city in self._cities} | set(SIDO_NAMES) | {alias + end for alias in SIDO_ALIASES for end in "시도"}

        self.n = len(items)
        self.avgdl = sum(self.doc_len) / max(self.n, 1)
        self.idf = {g: math.log(1 + (self.n - len(p) + 0.5) / (len(p) + 0.5)) for g, p in self.postings.items()}

    # ---------- 지역 ----------
    def places_in(self, text: str) -> tuple[set[str], set[tuple[str, str]]]:
        """말에 나온 (시·도들, (시·도, 시·군·구)들). 낱말의 앞에서부터 읽어, '해운대구' 속의 '대구'를 지역으로 보지 않는다."""
        sido: set[str] = set()
        found: set[tuple[str, str]] = set()
        for word in _WORD.findall(text):
            while word:
                near = {(name, r) for r in self._cities if not sido or r[0] in sido for name in {r[1], r[1][:-1] if len(r[1]) > 2 else r[1]} if word.startswith(name)
                        and (sido or SIDO_NAMES.get(name.removesuffix("시"), r[0]) == r[0])}      # '광주시'라고만 하면 경기도 광주시가 아니라 광주광역시로 본다
                city = max((name for name, _ in near), key=len, default="")
                province = max((name for name in SIDO_NAMES if word.startswith(name)), key=len, default="")
                if city and (len(city) > len(province) or sido):
                    cities = {r for name, r in near if name == city}
                    if not found or len(cities) == 1:       # '포항 북구'의 북구처럼 여러 곳에 있는 이름은 앞의 시를 따른다
                        found |= cities
                    word = word[len(city):]
                elif province:
                    sido.add(SIDO_NAMES[province])
                    word = word[len(province):]
                    if word[:1] in ("시", "도") and not any(word.startswith(city[:2]) for place, city in self._cities if place in sido):      # '서울시', '경기도'
                        word = word[1:]
                else:
                    break
        return sido, found

    # ---------- 검색 ----------
    def scores(self, query: str) -> dict[int, tuple[float, float]]:
        """혜택 번호 → (내용 점수, 질문 글자 중 일치한 비율). 지역은 점수에 넣지 않는다."""
        # 지역은 조건으로 따로 비교하므로 내용 검색어에서는 뺀다 (안 빼면 전국 혜택의 일치율이 깎인다). '장수수당'의 '장수'처럼 낱말 속의 글자는 둔다
        cleaned = _FILLER.sub(" ", " ".join(w for w in query.split() if w not in self._place_words))
        q_grams = list(dict.fromkeys(_grams(cleaned)))
        q_grams = [g for g in q_grams if g in self.idf]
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


BOKJIRO_PATH = Path(__file__).parent / "data" / "bokjiro_services.json"


def plain_name(name: str) -> str:
    """'장수수당 지급'과 '장수수당', '생계급여(맞춤형 급여)'와 '생계급여'는 같은 혜택이다. 빈칸과 기호를 없앤 이름을 받는다."""
    name = name.replace("맞춤형급여", "")
    return re.sub(r"(지원사업|지원|사업|지급)$", "", name) or name


def _key(it: dict) -> str:
    return re.sub(r"\s+", "", it["name"]) + "|" + re.sub(r"\s+", "", it["org"])


def _loose_key(it: dict) -> str:
    """정부24와 복지로에 조금 다르게 적힌 같은 혜택을 찾는 열쇠. 이름의 끝말과 중앙부처의 과 이름은 무시한다."""
    name = plain_name(re.sub(r"[\s()·ㆍ,-]", "", it["name"]))
    org = it["org"].split()[0] if it["org_type"] == "중앙행정기관" and it["org"] else it["org"].replace(" ", "")
    return f"{name}|{org}"


def load_index() -> "GovIndex | None":
    """정부24(공공서비스 API) + 복지로 목록 API 수집본을 합쳐 색인한다. 같은 혜택(이름+기관)은 한 번만 넣는다.
    수집 파일이 없으면 None."""
    if not DATA_PATH.exists() and not BOKJIRO_PATH.exists():
        return None
    items, seen, date = [], set(), ""
    from_gov24 = set()
    for path, source in ((DATA_PATH, "정부24"), (BOKJIRO_PATH, "복지로")):   # 설명이 자세한 정부24를 우선
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        date = date or data.get("collected_at", "")
        for it in data["items"]:
            k = _key(it)
            if k in seen or (source == "복지로" and _loose_key(it) in from_gov24):
                continue
            if source == "정부24":
                from_gov24.add(_loose_key(it))
            seen.add(k)
            it.setdefault("source", source)
            items.append(it)
    return GovIndex(items, date)
