"""AI가 혜택 글을 얼마나 맞게 읽는지 재는 시험. 정답은 결과를 보지 않은 AI 여러 개가 원문만 읽고 따로 적는다.

실행: python eval/read_exam.py --choose <이미 본 혜택 목록> <쓸 파일> <칸 이름들>      (문제로 쓸 혜택을 뽑는다)
      python eval/read_exam.py            (실제 AI로 읽고 results.json 에 원문과 함께 남긴다. 필요: GEMINI_API_KEY, collect.py 로 받은 자료)
read_samples.json 은 틀린 것을 보고 지시문을 고쳤으므로 연습용이고, read_samples2.json 이 처음 보는 문제다. 연습이 합격선을 넘을 때만 새 문제를 채점한다.
"""
import json
import os
import random
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import facts  # noqa: E402
import llm  # noqa: E402
import reader  # noqa: E402
from regions import LOCAL_TYPES, NATIONAL_TYPES, SIDO_TYPES  # noqa: E402

FILES = {"practice": "read_samples.json", "exam": "read_samples2.json"}
PARTS = ("money", "period", "income")      # 지역과 같은 혜택은 첫 시험에서 합격했다
SIZES = {"money": 150, "period": 80, "income": 80, "area": 80, "same": 100}


def load() -> list[dict]:
    return [{**it, "source": source} for name, source in reader.SOURCES for it in json.loads((reader.DATA / name).read_text(encoding="utf-8"))["items"]]


def choose(seen: set[str], parts: list[str]) -> dict[str, list[str]]:
    """칸마다 그 이야기가 있을 만한 혜택에서 뽑는다. seen: 지시문을 고칠 때 본 혜택"""
    items, similar, pick = [it for it in load() if it["id"] not in seen], reader.Similar(load()), random.Random(20261224)
    groups = {"money": lambda it: re.search(r"\d[\d,]*\s*(천|백|십|만|억)*\s*원", it["benefit"]), "period": lambda it: re.search(r"\d", it["deadline"]),
              "income": lambda it: "소득" in facts.source(it), "area": lambda it: it["org_type"] not in LOCAL_TYPES | SIDO_TYPES,
              "same": lambda it: similar.to(it)}
    chosen: dict[str, list[str]] = {}
    for name, fits in groups.items():
        if name not in parts:
            continue
        taken = {i for ids in chosen.values() for i in ids}
        pool = sorted(it["id"] for it in items if it["id"] not in taken and fits(it))
        if name == "area":                       # 전국 기관과 지역 기관을 반씩
            national = {it["id"] for it in items if it["org_type"] in NATIONAL_TYPES}
            chosen[name] = [i for side in (True, False) for i in pick.sample([i for i in pool if (i in national) is side], SIZES[name] // 2)]
        else:
            chosen[name] = pick.sample(pool, SIZES[name])
    return chosen


def solve(samples: dict[str, list[str]], items: list[dict], similar, save) -> dict:
    by_id = {it["id"]: it for it in items}
    todo = [by_id[i] for name in PARTS for i in samples[name] if i in by_id]
    results = {"samples": {name: samples[name] for name in PARTS}, "records": {}, "seconds": [], "texts": {it["id"]: reader._describe(0, it, similar.to(it)) for it in todo}, "near": {it["id"]: [s["id"] for s in similar.to(it)] for it in todo}}
    for _ in range(3):                           # 붐벼서 못 읽은 것은 두 번까지 다시 읽는다
        left = [it for it in todo if it["id"] not in results["records"]]
        for n in range(0, len(left), reader.BATCH):
            start = time.monotonic()
            try:
                results["records"].update(reader.read(left[n:n + reader.BATCH], similar, llm.chat))
                results["seconds"].append(round(time.monotonic() - start, 1))
            except llm.LLMUnavailable as e:
                print("AI 실패:", e, flush=True)
            save(results)
            time.sleep(reader.REST)
    return results


def main() -> None:
    if "--choose" in sys.argv:
        seen, path, *parts = sys.argv[2:]
        Path(path).write_text(json.dumps(choose(set(json.loads(Path(seen).read_text(encoding="utf-8"))), parts), indent=0) + "\n", encoding="utf-8")
        return
    llm.TIMEOUT, os.environ["GEMINI_MODEL_2"] = reader.TIMEOUT, ""      # 모델이 섞이지 않게 한다
    items, similar, results = load(), reader.Similar(load()), {}
    for part, name in FILES.items():
        def save(done: dict) -> None:
            (HERE / "results.json").write_text(json.dumps({**results, part: done}, ensure_ascii=False), encoding="utf-8")
        results[part] = solve(json.loads((HERE / name).read_text(encoding="utf-8")), items, similar, save)
        print(f"{part}: 읽음 {len(results[part]['records'])} / {len(results[part]['texts'])}")


if __name__ == "__main__":
    main()
