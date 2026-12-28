"""예전 버전의 폴더에 혜택 자료를 넣는다. 그 버전이 쓰던 길이로 자른다.   python eval/public_data.py <자료 폴더> <버전 폴더>"""
import json
import shutil
import sys
from pathlib import Path

LONG = {"target": 300, "benefit": 300, "phone": 40}      # AI가 글을 미리 읽기 전(facts.py 가 없을 때)에는 이만큼만 받았다


def cut(item: dict) -> dict:
    return {**item, **{name: item[name][:size] for name, size in LONG.items() if isinstance(item.get(name), str)}}


def main() -> None:
    source, folder = Path(sys.argv[1]), Path(sys.argv[2])
    for path in source.glob("*.json"):
        if (folder / "facts.py").exists():
            shutil.copy(path, folder / "data" / path.name)
        elif path.name != "readings.json":
            data = json.loads(path.read_text(encoding="utf-8"))
            (folder / "data" / path.name).write_text(json.dumps({**data, "items": [cut(i) for i in data["items"]]}, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
