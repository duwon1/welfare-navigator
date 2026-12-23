"""AI에 보내기 전에 주민등록번호를 가린다."""
import re

_RESIDENT_NUMBER = re.compile(
    r"(?<!\d)(?:19|20)?\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])"   # 생년월일로 읽히는 6자리
    r"\s{0,3}[-‐‑‒–—―−－ㅡ_~.·/]{0,2}\s{0,3}[1-8]\d{6}(?!\d)")      # 공백 수를 묶어 두지 않으면 긴 공백에서 매우 느려진다


def mask(text: str) -> str:
    return _RESIDENT_NUMBER.sub("[가린 번호]", text)
