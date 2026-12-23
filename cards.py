"""혜택 자료를 화면 카드로 바꾼다. 기호와 서식 말만 읽기 쉽게 고치고 뜻은 바꾸지 않는다."""
import calendar
import re
from datetime import date, datetime, timedelta, timezone

import conditions

MAX_SUMMARY, MAX_DEADLINE = 90, 80
CUT_AT = 300               # 자료를 받을 때 내용을 자르는 길이(collect.py). 이보다 길었으면 뒤에 다른 금액이 있을 수 있다
KINDS = (("주거", "home"), ("임신", "baby"), ("입양", "baby"), ("보육", "study"), ("교육", "study"), ("고용", "work"), ("일자리", "work"),
         ("의료", "health"), ("건강", "health"), ("보호", "care"), ("문화", "culture"), ("농림", "farm"), ("안전", "safety"), ("법률", "safety"),
         ("금융", "money"), ("생활", "money"))
HOW = {"기타 온라인신청": "온라인", "온라인신청 가능": "온라인", "인터넷": "온라인", "정부24온라인신청": "정부24", "방문신청": "방문",
       "E-mail": "이메일", "신청불필요": "신청 불필요", "직접입력": ""}
DEADLINE = {"상시신청": "상시", "접수기관 별 상이": "접수기관마다 다름"}

# '예산 소진 시 마감'처럼 앞으로의 이야기는 지우고, 이미 끝났다는 말이 남는지 본다
IF_CLOSED_RE = re.compile(r"(소진|마감)\s*시[^.※○ㅇ]{0,12}?(마감|종료|중단)")
CLOSED_RE = re.compile(r"(접수|신청|모집|예산|사업)[^.,※○ㅇ)]{0,16}?(마감|종료|소진|중단)\s*(\([^)]*\))?\s*(되었음|됨|완료|$|[)\]\-.,])|마감\s*(완료|되었음)|소진으로\s*(인해|사업)")

# 이름이나 기한에 새로 신청할 수 없다고 적힌 것
NO_NEW_RE = re.compile(r"신규\s*(신청|가입|모집|대상자)\s*(계획\s*)?(불가|폐지|없음|미\s*모집)")

# 신청 기간의 날짜: '2026. 3. 3.', "'26년 3월", 앞에 나온 해를 이어받는 '3. 16.'
DATE_RE = re.compile(r"(?:(?P<y>20\d\d|['’‘]\d\d|(?<!\d)\d\d(?=\s*년))\s*[.\-/년]\s*(?P<m>1[0-2]|0?[1-9])(?!\d|\s*(?:학|차|회|분|반))"
                     r"(?:\s*[.\-/월]\s*(?P<d>3[01]|[12]\d|0?[1-9])(?!\d))?"
                     r"|(?<![\d.])(?P<m2>1[0-2]|0?[1-9])\s*[.\-/월]\s*(?P<d2>3[01]|[12]\d|0?[1-9])?(?!\d))")
# 신청하는 사람마다 기한이 다르거나 시작한 때만 적힌 것은 날짜가 지났어도 끝난 것이 아니다
NOT_A_PERIOD_RE = re.compile(r"(로부터|날부터)([^.]{0,20}이내|\s*\d+\s*(개월|년|일))|출시")
ALWAYS_OPEN_RE = re.compile(r"매년|매해|매월|매달|매주|상시|연중|수시|계속|변동")
TILL_SPENT_RE = re.compile(r"소진\s*시?\s*까지")
TILDE_RE = re.compile(r"[~∼～]")
NO_END_RE = re.compile(r"[.\s]*[일월]?\s*중?\s*(?:\([^)]{1,3}\))?\s*(?:\d{1,2}:\d{2}|\d{1,2}시)?\s*(?:~|∼|～|부터|이후)")
TEL_RE = re.compile(r"0\d{1,3}-\d{3,4}-\d{4}|0\d{1,2}-120|0\d{8,11}|1\d{3}-\d{4}|1\d{7}|1\d{2,3}")

# ---------- 금액 ----------
UNITS = {"": 1, "천": 1_000, "만": 10_000, "십만": 100_000, "백만": 1_000_000, "천만": 10_000_000, "억": 100_000_000}
AMOUNT_RE = re.compile(r"((?:매월|매달|(?<![개\d])월|연간|매년|연|1인당|가구당|세대당|1인|1일|(?:분기|반기|학기)[별당]|매\s?(?:분기|반기|학기))\s*)?(최대\s*)?(\d[\d,]*(?:\.\d+)?)\s*(천만|백만|십만|만|억|천)?\s*원")
OTHER_MONEY_RE = re.compile(r"(사\s*업\s*비|지원\s*규모|예\s*산|(?<!저)소득|건강보험료|재산|매출|자산|시가|가액)[^○ㅇ]{0,8}$")                       # 지원 금액이 아닌 돈 → 건너뛴다
LIMIT_RE = re.compile(r"\s*(?:,[^○ㅇ]{0,14}원\s*)?(이하|미만|이상|초과)")            # '청년 5천만원, 그 외 6천만원 이하'도 조건이다
FOR_SOME_RE = re.compile(r"기준|\d\s*인\s*가구")                          # 가구원 수나 지역에 따라 다른 금액
UNSURE_BEFORE_RE = re.compile(r"(~|∼|～|-|단가|비용\s*[:：]|요금|수수료|부담금?|납부|저축|적립|보증금|시급)[^○ㅇ가-힣]{0,4}$|(당|총|최소)\s*$|수수료[는은가]\s[^○ㅇ]{0,6}$|\d\s*,\s*[가-힣·]{1,6}\s*$")      # 범위, 내가 내는 돈, 한 개당 값
UNSURE_AFTER_RE = re.compile(r"\s*(\(?\s*/|\([일월연년]|에\s*이용|추가|~|∼|～|[*×xX]\s*\d+(?!\d|\s*(?:개월|회|월))|적립\s*(?:후|하)|저축|납입|이하의)")
# '월 지급액 : 50만원', '10만원(인/월)'처럼 '월'이 떨어져 적힌 것
MONTHLY_BEFORE_RE = re.compile(r"(?<![개\d])월\s*(?:지급액|정액|최고|/)?\s*[:：(]?\s*$")
MONTHLY_AFTER_RE = re.compile(r"\s*\([^)]{0,6}/\s*월")
PERIOD_RE = re.compile(r"매월|격월|매달|월별|분기|반기|학기|1일|일일|하루|매주|매년")      # 금액에 붙지 않고 가까이 있으면 얼마마다 주는지 헷갈린다
MIXED_RE = re.compile(r"[\d억천백십만]\s*$")                                     # '1천5백만원'의 '1천'
NO_WON_RE = re.compile(r"\d\s*(천만|백만|십만|만|억)(?!\s*원|\s*\d)|\d,\d{3}(?!,\d)\s*(?=[-–~,/)\]○ㅇ]|$)")                # '출생시 100만, 월10만'처럼 '원' 없이 쓴 다른 금액
NOT_GIVEN_RE = re.compile(r"캐시백|할인|인센티브|한도\s*내\s*\d|대출|융자|이차보전|안전보험|후유장해|상해\s*사망")      # 쓰거나 빌리는 돈, 사고가 났을 때의 돈
MIN_AMOUNT, MAX_AMOUNT = 10_000, 100_000_000             # 1억원이 넘으면 한 사람이 아니라 사업 전체의 돈이다


def _money(won: int) -> str:
    if won % 10_000:
        return f"{won:,}원"
    eok, man = divmod(won // 10_000, 10_000)
    return " ".join(filter(None, [f"{eok}억" if eok else "", f"{man:,}만" if man else ""])) + "원"


def amount(item: dict) -> dict | None:
    """받는 돈이 분명할 때만 {"label": "월 최대", "value": "20만원"}. 금액이 여러 개이거나 헷갈리면 None."""
    if item.get("support_type") not in ("현금", "이용권") or len(item["benefit"]) >= CUT_AT or NOT_GIVEN_RE.search(item["name"] + item["benefit"]) \
            or NO_WON_RE.search(item["benefit"]):
        return None
    text, found = re.sub(r"\s+", " ", item["benefit"]), {}
    for m in AMOUNT_RE.finditer(text):
        before, after = text[max(0, m.start() - 16):m.start()], text[m.end():m.end() + 20]
        if OTHER_MONEY_RE.search(before):
            continue
        if UNSURE_AFTER_RE.match(after):
            return None
        if LIMIT_RE.match(after):
            continue
        if FOR_SOME_RE.search(before) or UNSURE_BEFORE_RE.search(before):
            return None
        monthly = (m[1] or "").strip() not in ("월", "매월", "매달") and (MONTHLY_BEFORE_RE.search(before) or MONTHLY_AFTER_RE.match(after))
        if (not m[1] and not m[2] and MIXED_RE.search(before)) or (not monthly and not PERIOD_RE.search(m[1] or "") and (m[1] or "").strip() not in ("월", "연", "연간")
                                                                   and PERIOD_RE.search(before + " " + after[:12])):
            return None
        won = round(float(m[3].replace(",", "")) * UNITS[m[4] or ""])
        most = "최대" if monthly and "최고" in monthly[0] else ""
        found.setdefault(won, " ".join(part.strip() for part in ("월" if monthly else "", "" if monthly and MONTHLY_AFTER_RE.match(after) else m[1], m[2], most) if part) or "지원 금액")
    if len(found) != 1:
        return None
    (won, label), = found.items()
    return {"label": label, "value": _money(won)} if MIN_AMOUNT <= won <= MAX_AMOUNT else None


# ---------- 글 ----------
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


def _is_over(text: str, today: date) -> bool:
    """신청 기간의 마지막 날이 지났는가? 해마다 열거나 끝이 정해지지 않았거나 연도를 모르면 아니라고 본다."""
    if ALWAYS_OPEN_RE.search(text):
        return False
    text = re.sub(r"(?<!\d)(20\d\d)(\d\d)(\d\d)(?!\d)", r"\1.\2.\3", text)
    text = re.sub(r"\((20\d\d)년\)|(20\d\d)(?=\s+\d{1,2}\s*\.)", lambda m: f"{m[1] or m[2]}.", text)      # '(2026년) 4. 20.', '2026 4. 20.'
    text = re.sub(r"(\d{1,2})월\s*(\d{1,2})일?\s*[~∼～]\s*(\d{1,2})일", r"\1월 \2일 ~ \1월 \3일", text)          # '6월 17일 ~ 30일'
    days, year, end, ranged = [], None, 0, False
    for m in DATE_RE.finditer(text):
        month, day = int(m["m"] or m["m2"]), m["d"] or m["d2"]
        if m["y"]:
            year = 2000 + int(m["y"][-2:])
        elif year is None:
            continue
        last = calendar.monthrange(year, month)[1]
        found = date(year, month, min(int(day), last) if day else last)
        joined = bool(days) and bool(TILDE_RE.search(text[end:m.start()]))
        if not m["y"] and joined and found < days[-1]:       # 12.1 ~ 1.15 처럼 해를 넘긴다
            found = found.replace(year=year + 1, day=min(found.day, 28))
        days.append(found)
        end, ranged = m.end(), ranged or joined
    if not ranged and (TILL_SPENT_RE.search(text) or NOT_A_PERIOD_RE.search(text)):      # 끝나는 날을 적지 않았다
        return False
    return bool(days) and max(days) < today and not NO_END_RE.match(text[end:])


def today() -> date:
    return datetime.now(timezone(timedelta(hours=9))).date()      # 한국 날짜


def is_closed(item: dict, on: date) -> bool:
    if NO_NEW_RE.search(item["name"]) or NO_NEW_RE.search(item["deadline"]):
        return True
    if _is_over(item["deadline"], on) or re.search(r"운영\s*중단", item["deadline"]):
        return True
    for field in ("name", "summary", "benefit", "deadline"):
        text = IF_CLOSED_RE.sub("", " ".join((item[field] or "").split()))
        if field == "deadline" and re.search(r"매년|매해", text):      # '매해 상반기 신청접수 마감'은 해마다 여는 것이다
            continue
        for m in CLOSED_RE.finditer(text):
            when = [d for d in DATE_RE.finditer(text[max(0, m.start() - 20):m.end()]) if d["y"] and d["d"]]
            if not when or (2000 + int(when[-1]["y"][-2:]), int(when[-1]["m"]), int(when[-1]["d"])) < (on.year, on.month, on.day):      # '12월 31일 사업종료'는 그날까지 열려 있다
                return True
    return False


def make(item: dict, judged: dict[str, str], on: date | None = None) -> dict:
    labels = lambda result: [conditions.FIELD_LABELS[k] for k, v in judged.items() if v == result]
    first_category = (item.get("category") or "").split("||")[0]
    return {"id": item["id"], "name": item["name"], "link": item["link"], "org": item["org"],
            "kind": next((kind for word, kind in KINDS if word in first_category), "etc"),
            "summary": _short(item["summary"] or item["benefit"], MAX_SUMMARY), "amount": amount(item), "how": _how(item["how_to_apply"]),
            "deadline": DEADLINE.get(item["deadline"]) or _short(item["deadline"], MAX_DEADLINE), "contact": _contact(item["phone"]),
            "closed": is_closed(item, on or today()),
            "matched": labels("match"), "to_check": labels("unknown")}
