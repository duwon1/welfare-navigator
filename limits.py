"""AI 사용 제한. 공개 주소에서 모르는 사람이 AI 한도를 쓰지 못하게 막는다."""
import hmac
import os
import threading
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
DEFAULT_DAILY_LIMIT = 100
_lock = threading.Lock()
_day = None
_used = 0
_local = False


def run_locally() -> None:
    """PC에서 python app.py 로 켰을 때만 부른다."""
    global _local
    _local = True


def is_public() -> bool:
    """공개 주소에서 도는 중인가? PC에서 직접 켠 경우가 아니면 모두 공개로 본다 (설정을 빠뜨려도 AI가 열리지 않게)."""
    return not _local


def ai_allowed(code: str) -> bool:
    """PC에서는 항상 허용. 공개 주소에서는 체험 코드가 맞아야 하고, DEMO_CODE를 안 넣었으면 모두 막는다."""
    if not is_public():
        return True
    expected = os.getenv("DEMO_CODE", "").strip()
    return bool(expected) and hmac.compare_digest(code.strip().encode(), expected.encode())


def take_daily(now: datetime | None = None) -> bool:
    """오늘(한국 시간) AI를 쓸 횟수가 남았으면 하나 쓰고 True.
    서버가 여러 개로 나뉘면 각각 세므로 정확한 전체 상한은 아니다."""
    global _day, _used
    today = (now or datetime.now(timezone.utc)).astimezone(KST).date()
    limit = int(os.getenv("AI_DAILY_LIMIT") or DEFAULT_DAILY_LIMIT)
    with _lock:
        if _day != today:
            _day, _used = today, 0
        if _used >= limit:
            return False
        _used += 1
        return True


def reset() -> None:
    """횟수를 처음으로 되돌린다 (테스트용)."""
    global _day, _used
    with _lock:
        _day, _used = None, 0
