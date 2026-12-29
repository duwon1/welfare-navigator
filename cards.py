"""혜택 자료를 화면 카드로 바꾼다. 금액과 접수 끝남은 AI가 읽어 둔 값(facts.py)과 확인할 때(confirm.py) 안 것을 보여 주고, 여기서 글을 읽지 않는다."""
import re
from datetime import date, datetime, timedelta, timezone

import conditions

MAX_SUMMARY, MAX_DEADLINE = 90, 80
# 아래 표는 공공데이터가 정해 둔 칸 값을 화면의 그림과 말로 바꾼다. 값이 똑같을 때만 쓴다
KINDS = {"주거·자립": "home", "주거": "home", "임신·출산": "baby", "입양·위탁": "baby", "보육·교육": "study", "보육": "study", "교육": "study", "고용·창업": "work", "일자리": "work",
         "보건·의료": "health", "신체건강": "health", "정신건강": "health", "보호·돌봄": "care", "문화·환경": "culture", "문화·여가": "culture", "농림축산어업": "farm",
         "행정·안전": "safety", "안전·위기": "safety", "법률": "safety", "생활안정": "money", "생활지원": "money", "서민금융": "money"}
HOW = {"기타 온라인신청": "온라인", "온라인신청 가능": "온라인", "인터넷": "온라인", "정부24온라인신청": "정부24", "방문신청": "방문",
       "E-mail": "이메일", "신청불필요": "신청 불필요", "직접입력": ""}
DEADLINE = {"상시신청": "상시", "접수기관 별 상이": "접수기관마다 다름"}

TEL_RE = re.compile(r"0\d{1,3}-\d{3,4}-\d{4}|0\d{1,2}-120|0\d{8,11}|1\d{3}-\d{4}|1\d{7}|1\d{2,3}")


def _short(text: str, limit: int) -> str:
    text = " ".join(re.sub(r"(^|\s)[○ㅇ●◦□■▶※*-]+(?=\s)", " ", " " + text).split())
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def _how(text: str) -> str:
    words = [HOW.get(w.strip(), w.strip()) for w in re.split(r"\|\||,", text)]
    return ", ".join(dict.fromkeys(filter(None, words)))[:60]


def _contact(text: str) -> dict:
    """'국토교통부/044-201-3640' → 이름과 전화번호. 0으로만 된 번호와 자료를 받을 때 끝이 잘린 번호는 버리고, 걸 수 있는 첫 번호를 쓴다."""
    found = []
    for one in text.split("||"):
        one = re.sub(r"\(?(0\d{1,2})\)\s*(?=\d)", r"\1-", one.strip())                    # 051)209-0931 → 051-209-0931
        m = re.search(r"\d[\d-]{2,}$", one)
        name, tel = (one[:m.start()] if m else one).strip(" /")[:40], m[0] if m else ""
        if TEL_RE.fullmatch(tel) and tel.strip("0-"):
            return {"name": name, "tel": tel}
        found.append(f"{name} {tel}".strip() if re.fullmatch(r"\d{3,4}-\d{4}", tel) else name)      # 지역번호가 없으면 글자로만 보여 준다
    return {"name": found[0], "tel": ""}


def today() -> date:
    return datetime.now(timezone(timedelta(hours=9))).date()      # 한국 날짜


def is_closed(item: dict, on: date) -> bool:
    read = item.get("facts") or {}
    return bool(read.get("stopped") or (read.get("last_day") and read["last_day"] < on.isoformat()))


def make(item: dict, judged: dict[str, str], on: date | None = None, closed: bool = False) -> dict:
    """closed: 확인할 때(confirm.py) 옮긴 마지막 날이 지났는가. 미리 읽어 둔 것은 여기서 본다."""
    labels = lambda result: [conditions.FIELD_LABELS[k] for k, v in judged.items() if v == result]
    first_category = (item.get("category") or "").split("||")[0]
    return {"id": item["id"], "name": item["name"], "link": item["link"], "org": item["org"],
            "kind": KINDS.get(first_category, "etc"),
            "summary": _short(item["summary"] or item["benefit"], MAX_SUMMARY), "amount": (item.get("facts") or {}).get("amount"), "how": _how(item["how_to_apply"]),
            "deadline": DEADLINE.get(item["deadline"]) or _short(item["deadline"], MAX_DEADLINE), "contact": _contact(item["phone"]),
            "closed": closed or is_closed(item, on or today()),
            "matched": labels("match"), "to_check": labels("unknown")}
