"""AI에 보내기 전에 주민등록번호를 가린다."""
import re

_RESIDENT_NUMBER = re.compile(r"(?<!\d)\d{6}\s*-?\s*[1-8]\d{6}(?!\d)")


def mask(text: str) -> str:
    return _RESIDENT_NUMBER.sub("[가린 번호]", text)
