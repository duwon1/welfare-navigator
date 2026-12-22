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
DATA_DIR = Path(__file__).parent / "data"
FILES = ("gov24_services.json", "bokjiro_services.json")
RETRIES = 4


def download() -> bytes:
    for attempt in range(1, RETRIES + 1):
        try:
            with urllib.request.urlopen(URL, timeout=60) as resp:
                return resp.read()
        except NETWORK_ERRORS as e:
            print(f"데이터 파일 받기 {attempt}번째 실패: {type(e).__name__}")
            if attempt == RETRIES:
                raise
            time.sleep(attempt * 5)      # 파일을 새로 올리는 몇 초 동안은 없을 수 있다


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
    return 0


if __name__ == "__main__":
    sys.exit(main())
