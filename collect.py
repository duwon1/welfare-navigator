"""공공데이터포털에서 혜택을 모두 받아 data/ 에 저장한다. GitHub Actions가 하루에 한 번 실행한다.

받는 것: 정부24 공공서비스 목록과 지원조건, 복지로 중앙부처·지자체 복지서비스 목록
실행: python collect.py   (필요: DATA_GO_KR_KEY, 공공데이터포털의 일반 인증키)
"""
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.odcloud.kr/api/gov24/v3/serviceList"
CONDITIONS_URL = "https://api.odcloud.kr/api/gov24/v3/supportConditions"   # 혜택별 나이·상황 조건
OUT_PATH = Path(__file__).parent / "data" / "gov24_services.json"
BOKJIRO_PATH = Path(__file__).parent / "data" / "bokjiro_services.json"
# 한국사회보장정보원 복지서비스 목록 API (복지로) — 같은 인증키를 쓴다
BOKJIRO_CENTRAL = "https://apis.data.go.kr/B554287/NationalWelfareInformationsV001/NationalWelfarelistV001"
BOKJIRO_LOCAL = "https://apis.data.go.kr/B554287/LocalGovernmentWelfareInformations/LcgvWelfarelist"
BOKJIRO_ROWS = 500
PER_PAGE = 1000
RETRIES = 5
# 다시 시도할 만한 오류. URLError·시간 초과·연결 끊김은 모두 OSError에 속한다
NETWORK_ERRORS = (OSError, http.client.IncompleteRead, http.client.BadStatusLine)
KST = timezone(timedelta(hours=9))   # 빌드 서버가 외국에 있어도 기준일은 한국 날짜로 적는다
MAX_TEXT = 1000          # 지원대상과 지원내용의 길이. AI가 뒷부분까지 읽을 수 있게 한다
MIN_RATIO = 0.9          # 전체 건수의 이 비율보다 적게 받으면 실패로 본다


class AuthError(RuntimeError):
    """인증키가 틀렸거나 활용신청이 승인되지 않았을 때 (다시 시도해도 소용없다)."""


def clean(value, limit: int) -> str:
    """줄바꿈·공백을 정리하고 길이를 제한한다 (토큰과 파일 크기 절약)."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


def normalize(row: dict) -> dict:
    """API 한 행을 챗봇이 쓰는 형식으로 바꾼다."""
    return {
        "id": row.get("서비스ID", ""),
        "name": clean(row.get("서비스명"), 100),
        "summary": clean(row.get("서비스목적요약"), 200),
        "target": clean(row.get("지원대상"), MAX_TEXT),
        "benefit": clean(row.get("지원내용"), MAX_TEXT),
        "how_to_apply": clean(row.get("신청방법"), 150),
        "deadline": clean(row.get("신청기한"), 100),
        "org": clean(row.get("소관기관명"), 60),
        "org_type": clean(row.get("소관기관유형"), 30),
        "category": clean(row.get("서비스분야"), 30),
        "user_type": clean(row.get("사용자구분"), 30),
        "support_type": clean(row.get("지원유형"), 30),
        "phone": clean(row.get("전화문의"), 80),
        "link": clean(row.get("상세조회URL"), 300),
        "views": int(row.get("조회수") or 0),
    }


def fetch_page(key: str, page: int, url: str = BASE_URL) -> dict:
    url = f"{url}?page={page}&perPage={PER_PAGE}&serviceKey={key}"
    last_error = None
    for attempt in range(1, RETRIES + 1):
        try:
            with urllib.request.urlopen(url, timeout=60) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise AuthError("인증키가 올바르지 않거나 활용신청이 승인되지 않았어요.") from None
            last_error = e
            time.sleep(attempt * 2)
        except (*NETWORK_ERRORS, json.JSONDecodeError) as e:
            last_error = e
            time.sleep(attempt * 2)
    # 키가 오류 메시지에 섞여 출력되지 않도록 원인만 알린다
    raise RuntimeError(f"{page}페이지 수집 실패: {type(last_error).__name__}")


def parse_conditions(row: dict) -> dict:
    """지원조건 한 행에서 나이 범위와 켜진 조건 코드만 남긴다. 나이가 비었거나 0~0이면 모르는 것으로 본다."""
    start, end = (int(row.get(code) or 0) for code in ("JA0110", "JA0111"))
    age = [start, end or 120] if start or end else None
    flags = sorted(code for code, value in row.items() if code.startswith("JA") and value == "Y")
    return {"age": age, "flags": flags}


def collect_conditions(key: str, log=print) -> dict[str, dict]:
    """서비스ID → 지원조건."""
    found, page, got = {}, 1, 0
    while True:
        body = fetch_page(key, page, CONDITIONS_URL)
        rows = body.get("data", [])
        found.update({r["서비스ID"]: parse_conditions(r) for r in rows if r.get("서비스ID")})
        got += len(rows)
        log(f"정부24 지원조건 {page}페이지: {len(rows)}건 (누적 {got} / 전체 {body.get('totalCount')})")
        if not rows or got >= (body.get("totalCount") or 0):
            return found
        page += 1


def _xml_page(url: str) -> ET.Element:
    last_error = None
    for attempt in range(1, RETRIES + 1):
        try:
            with urllib.request.urlopen(url, timeout=60) as resp:
                root = ET.fromstring(resp.read())
            if root.findtext("resultCode") not in ("0", "00", None):
                raise RuntimeError("API 오류 응답")
            return root
        except (*NETWORK_ERRORS, ET.ParseError, RuntimeError) as e:
            last_error = e
            time.sleep(attempt * 2)
    raise RuntimeError(f"복지로 API 수집 실패: {type(last_error).__name__}")


def _bokjiro_item(el: ET.Element, central: bool) -> dict:
    t = lambda tag: clean(el.findtext(tag), 300)
    if central:
        org, org_type = t("jurMnofNm") + (" " + t("jurOrgNm") if t("jurOrgNm") else ""), "중앙행정기관"
        themes, life, how = t("intrsThemaArray"), "", ("온라인신청 가능" if el.findtext("onapPsbltYn") == "Y" else "")
        phone = t("rprsCtadr")
    else:
        sido, sgg = t("ctpvNm"), t("sggNm")
        sgg = "" if sgg == "-" else sgg
        org, org_type = (f"{sido} {sgg}".strip()), ("시군구" if sgg else "광역시도")
        themes, life, how, phone = t("intrsThemaNmArray"), t("lifeNmArray"), t("aplyMtdNm"), ""
    cycle, kind = t("sprtCycNm"), t("srvPvsnNm")
    return {
        "id": t("servId"), "name": clean(el.findtext("servNm"), 100), "summary": clean(el.findtext("servDgst"), 200),
        "target": clean(f"{life} {themes}", 300),                 # 검색에 쓰이도록 생애주기·관심주제를 넣는다
        "benefit": clean(f"{kind} {('(' + cycle + ')') if cycle else ''}", 100),
        "how_to_apply": how, "deadline": "", "org": org, "org_type": org_type,
        "category": themes.split(",")[0].strip()[:30], "user_type": life.split(",")[0].strip()[:30],
        "support_type": kind, "phone": phone, "link": clean(el.findtext("servDtlLink"), 300),
        "views": int(el.findtext("inqNum") or 0), "source": "복지로",
    }


def collect_bokjiro(key: str, log=print) -> list[dict]:
    items = []
    for label, base, central in (("중앙부처", BOKJIRO_CENTRAL, True), ("지자체", BOKJIRO_LOCAL, False)):
        page, got, expected = 1, 0, 0
        while True:
            extra = "&callTp=L&srchKeyCode=003" if central else ""
            root = _xml_page(f"{base}?pageNo={page}&numOfRows={BOKJIRO_ROWS}{extra}&serviceKey={key}")
            rows = root.findall("servList")
            total = int(root.findtext("totalCount") or 0)
            expected = max(expected, total)
            items += [_bokjiro_item(r, central) for r in rows if r.findtext("servNm")]
            got += len(rows)
            log(f"복지로 {label} {page}페이지: {len(rows)}건 (누적 {got} / 전체 {total})")
            if not rows or got >= total:
                break
            page += 1
        if not expected or got < expected * MIN_RATIO:
            raise RuntimeError(f"복지로 {label}를 다 받지 못했습니다: {got} / {expected}건")
    return items


def _save(path: Path, source: str, items: list[dict], collected_at: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"collected_at": collected_at, "source": source, "items": items}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def run(key: str, log=print) -> bool:
    """정부24와 복지로를 모두 받아 저장한다. 하나라도 다 받지 못하면 저장하지 않고 False.
    키는 요청 주소에만 쓰고 로그·오류 메시지에는 넣지 않는다."""
    items, page, total = [], 1, 0
    while True:
        body = fetch_page(key, page)
        total = body.get("totalCount") or total
        rows = body.get("data", [])
        items += [normalize(r) for r in rows if r.get("서비스명")]
        log(f"정부24 {page}페이지: {len(rows)}건 (누적 {len(items)} / 전체 {total})")
        if len(items) >= total or len(rows) < PER_PAGE:
            break
        page += 1
    if not items or len(items) < total * MIN_RATIO:
        log(f"정부24를 다 받지 못했습니다: {len(items)} / {total}건")
        return False

    try:
        conditions = collect_conditions(key, log)
        bokjiro = collect_bokjiro(key, log)
    except RuntimeError as e:
        log(str(e))
        return False
    for it in items:
        it["cond"] = conditions.get(it["id"])
    known = sum(it["cond"] is not None for it in items)
    if known < len(items) * MIN_RATIO:
        log(f"지원조건을 다 받지 못했습니다: {known} / {len(items)}건")
        return False

    OUT_PATH.parent.mkdir(exist_ok=True)
    now = datetime.now(KST).isoformat(timespec="seconds")
    _save(OUT_PATH, "행정안전부_대한민국 공공서비스(혜택) 정보", items, now)
    _save(BOKJIRO_PATH, "한국사회보장정보원_복지서비스(복지로)", bokjiro, now)
    log(f"저장 완료: 정부24 {len(items)}건, 복지로 {len(bokjiro)}건")
    return True


def main() -> int:
    key = os.getenv("DATA_GO_KR_KEY", "").strip()
    if not key:
        print("DATA_GO_KR_KEY가 없습니다. 공공데이터포털 인증키를 환경 변수나 .env에 넣어 주세요.")
        return 1
    try:
        return 0 if run(key) else 1
    except RuntimeError as e:
        print(e)
    except Exception as e:                    # 요청 주소에 든 키가 오류 문구로 나오지 않게 종류만 알린다
        print(f"수집 실패: {type(e).__name__}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
