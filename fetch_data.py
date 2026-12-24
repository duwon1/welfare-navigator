"""배포할 때 쓴다. GitHub Actions가 하루 한 번 받아 Releases에 올려 둔 공공데이터를 가져와 data/ 에 푼다.

공공데이터 서버에 직접 접속하지 않으므로 키가 필요 없고, 그쪽이 잠시 멈춰도 마지막으로 받은 자료로 배포된다.
"""
import io
import json
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from collect import NETWORK_ERRORS

URL = "https://github.com/duwon1/welfare-navigator/releases/download/data/benefits-data.zip"
READ_URL = "https://github.com/duwon1/welfare-navigator/releases/download/data/benefits-read.zip"      # AI가 읽어 둔 것 (reader.py)
READ_FILE = "readings.json"
DATA_DIR = Path(__file__).parent / "data"
FILES = ("gov24_services.json", "bokjiro_services.json")
RETRIES = 4


def download(url: str = URL) -> bytes:
    for attempt in range(1, RETRIES + 1):
        try:
            with urllib.request.urlopen(url, timeout=60) as resp:
                return resp.read()
        except NETWORK_ERRORS as e:
            print(f"데이터 파일 받기 {attempt}번째 실패: {type(e).__name__}")
            if attempt == RETRIES:
                raise
            time.sleep(attempt * 5)      # 파일을 새로 올리는 몇 초 동안은 없을 수 있다


def fetch_readings() -> None:
    """AI가 읽어 둔 것을 받는다. 없어도 사이트는 돌고, 카드의 금액과 접수 끝남 같은 표시만 빠진다."""
    try:
        with zipfile.ZipFile(io.BytesIO(download(READ_URL))) as z:
            body = z.read(READ_FILE)
        count = len(json.loads(body)["records"])
    except (*NETWORK_ERRORS, zipfile.BadZipFile, KeyError, ValueError, TypeError) as e:
        print(f"AI가 읽어 둔 것을 받지 못했습니다: {type(e).__name__}")
        return
    (DATA_DIR / READ_FILE).write_bytes(body)
    print(f"AI가 읽어 둔 혜택: {count:,}개")


def main() -> int:
    try:
        with zipfile.ZipFile(io.BytesIO(download())) as z:
            contents = {name: z.read(name) for name in FILES}
        counts = {name: len(json.loads(body)["items"]) for name, body in contents.items()}
    except (*NETWORK_ERRORS, zipfile.BadZipFile, KeyError, ValueError, TypeError) as e:
        print(f"데이터 파일을 쓸 수 없습니다: {type(e).__name__}")
        return 1
    if not all(counts.values()):
        print(f"비어 있는 데이터가 있습니다: {counts}")
        return 1
    DATA_DIR.mkdir(exist_ok=True)
    for name, body in contents.items():
        (DATA_DIR / name).write_bytes(body)
    print(f"데이터 준비 완료: {counts}")
    fetch_readings()
    return 0


if __name__ == "__main__":
    sys.exit(main())
