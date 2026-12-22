"""혜택 자료를 화면 카드로 바꾼다. 기호와 서식 말만 읽기 쉽게 고치고 뜻은 바꾸지 않는다."""
import re

import conditions

MAX_SUMMARY = 90
KINDS = (("주거", "home"), ("임신", "baby"), ("입양", "baby"), ("보육", "study"), ("교육", "study"), ("고용", "work"), ("일자리", "work"),
         ("의료", "health"), ("건강", "health"), ("보호", "care"), ("문화", "culture"), ("농림", "farm"), ("안전", "safety"), ("법률", "safety"),
         ("금융", "money"), ("생활", "money"))
HOW = {"기타 온라인신청": "온라인", "온라인신청 가능": "온라인", "인터넷": "온라인", "정부24온라인신청": "정부24", "방문신청": "방문",
       "E-mail": "이메일", "신청불필요": "신청 불필요", "직접입력": ""}
DEADLINE = {"상시신청": "상시", "접수기관 별 상이": "접수기관마다 다름"}

# '예산 소진 시 마감'처럼 앞으로의 이야기는 지우고, 이미 끝났다는 말이 남는지 본다
IF_CLOSED_RE = re.compile(r"(소진|마감)\s*시[^.※○ㅇ]{0,12}?(마감|종료|중단)")
CLOSED_RE = re.compile(r"(접수|신청|모집|예산|사업)[^.,※○ㅇ)]{0,16}?(마감|종료|소진|중단)\s*(\([^)]*\))?\s*(되었음|됨|완료|$|[)\]\-.,])|마감\s*(완료|되었음)|소진으로\s*(인해|사업)")

# ---------- 금액 ----------
UNITS = {"": 1, "천": 1_000, "만": 10_000, "십만": 100_000, "백만": 1_000_000, "천만": 10_000_000, "억": 100_000_000}
AMOUNT_RE = re.compile(r"((?:매월|매달|월|연간|매년|연|1인당|가구당|세대당|1인)\s*)?(최대\s*)?(\d[\d,]*(?:\.\d+)?)\s*(천만|백만|십만|만|억|천)?\s*원")
OTHER_MONEY_RE = re.compile(r"(사업비|예산|소득|재산|매출|자산|시가|가액)[^○ㅇ]{0,8}$")                       # 지원 금액이 아닌 돈 → 건너뛴다
LIMIT_RE = re.compile(r"\s*(이하|미만|이상|초과)")
FOR_SOME_RE = re.compile(r"기준|\d\s*인\s*가구")                          # 가구원 수나 지역에 따라 다른 금액
UNSURE_BEFORE_RE = re.compile(r"(~|∼|～|-|단가|비용\s*[:：]|요금|수수료|부담금?|납부|저축|적립|보증금|시급)[^○ㅇ가-힣]{0,4}$|당\s*$")      # 범위, 내가 내는 돈, 한 개당 값
UNSURE_AFTER_RE = re.compile(r"\s*(\(?\s*/|\(일|에\s*이용|추가|~|∼|～)")
MIN_AMOUNT = 10_000


def _money(won: int) -> str:
    if won % 10_000:
        return f"{won:,}원"
    eok, man = divmod(won // 10_000, 10_000)
    return " ".join(filter(None, [f"{eok}억" if eok else "", f"{man:,}만" if man else ""])) + "원"


def amount(item: dict) -> dict | None:
    """받는 돈이 분명할 때만 {"label": "월 최대", "value": "20만원"}. 금액이 여러 개이거나 헷갈리면 None."""
    if item.get("support_type") not in ("현금", "이용권"):
        return None
    text, found = re.sub(r"\s+", " ", item["benefit"]), {}
    for m in AMOUNT_RE.finditer(text):
        before, after = text[max(0, m.start() - 16):m.start()], text[m.end():m.end() + 8]
        if OTHER_MONEY_RE.search(before) or LIMIT_RE.match(after):
            continue
        if FOR_SOME_RE.search(before) or UNSURE_BEFORE_RE.search(before) or UNSURE_AFTER_RE.match(after):
            return None
        won = round(float(m[3].replace(",", "")) * UNITS[m[4] or ""])
        found.setdefault(won, " ".join(part.strip() for part in m.group(1, 2) if part) or "지원 금액")
    if len(found) != 1:
        return None
    (won, label), = found.items()
    return {"label": label, "value": _money(won)} if won >= MIN_AMOUNT else None


# ---------- 글 ----------
def _summary(item: dict) -> str:
    text = re.sub(r"(^|\s)[○ㅇ●◦□■▶※*-]+(?=\s)", " ", " " + (item["summary"] or item["benefit"]))
    text = " ".join(text.split())
    return text if len(text) <= MAX_SUMMARY else text[:MAX_SUMMARY].rstrip() + "…"


def _how(text: str) -> str:
    words = [HOW.get(w.strip(), w.strip()) for w in re.split(r"\|\||,", text)]
    return ", ".join(dict.fromkeys(filter(None, words)))[:60]


def _contact(text: str) -> dict:
    """'국토교통부/044-201-3640' → 이름과 전화번호. 0으로만 된 번호는 없는 번호다."""
    first = text.split("||")[0].strip()
    m = re.search(r"\d[\d-]{2,}$", first)
    tel = m[0] if m and m[0].strip("0-") else ""
    return {"name": (first[:m.start()] if m else first).strip(" /")[:40], "tel": tel}


def _closed(item: dict) -> bool:
    texts = (IF_CLOSED_RE.sub("", " ".join((item[field] or "").split())) for field in ("name", "summary", "benefit", "deadline"))
    return any(CLOSED_RE.search(text) for text in texts)


def make(item: dict, judged: dict[str, str]) -> dict:
    labels = lambda result: [conditions.FIELD_LABELS[k] for k, v in judged.items() if v == result]
    first_category = (item.get("category") or "").split("||")[0]
    return {"id": item["id"], "name": item["name"], "link": item["link"], "org": item["org"],
            "kind": next((kind for word, kind in KINDS if word in first_category), "etc"),
            "summary": _summary(item), "amount": amount(item), "how": _how(item["how_to_apply"]),
            "deadline": DEADLINE.get(item["deadline"], item["deadline"])[:40], "contact": _contact(item["phone"]), "closed": _closed(item),
            "matched": labels("match"), "to_check": labels("unknown")}
