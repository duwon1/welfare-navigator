"""AI가 혜택 글을 얼마나 맞게 읽는지 재는 시험. 정답은 결과를 보지 않은 AI 여러 개가 원문만 읽고 따로 적는다.

실행: python eval/read_exam.py --choose   (문제로 쓸 혜택을 뽑아 read_samples.json 에 적는다. 한 번만)
      python eval/read_exam.py            (실제 AI로 읽고 results.json 에 원문과 함께 남긴다. 필요: GEMINI_API_KEY, collect.py 로 받은 자료)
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

SIZES = {"money": 150, "period": 80, "income": 80, "area": 80, "same": 100}


def load() -> list[dict]:
    return [{**it, "source": source} for name, source in reader.SOURCES for it in json.loads((reader.DATA / name).read_text(encoding="utf-8"))["items"]]


def choose(seen: set[str]) -> dict[str, list[str]]:
    """칸마다 그 이야기가 있을 만한 혜택에서 뽑는다. seen: 지시문을 고칠 때 본 혜택"""
    items, similar, pick = [it for it in load() if it["id"] not in seen], reader.Similar(load()), random.Random(20261224)
    groups = {"money": lambda it: re.search(r"\d[\d,]*\s*(천|백|십|만|억)*\s*원", it["benefit"]), "period": lambda it: re.search(r"\d", it["deadline"]),
              "income": lambda it: "소득" in facts.source(it), "area": lambda it: it["org_type"] not in LOCAL_TYPES | SIDO_TYPES,
              "same": lambda it: similar.to(it)}
    chosen: dict[str, list[str]] = {}
    for name, fits in groups.items():
        taken = {i for ids in chosen.values() for i in ids}
        pool = sorted(it["id"] for it in items if it["id"] not in taken and fits(it))
        if name == "area":                       # 전국 기관과 지역 기관을 반씩
            national = {it["id"] for it in items if it["org_type"] in NATIONAL_TYPES}
            chosen[name] = [i for side in (True, False) for i in pick.sample([i for i in pool if (i in national) is side], SIZES[name] // 2)]
        else:
            chosen[name] = pick.sample(pool, SIZES[name])
    return chosen


def main() -> None:
    path = HERE / "read_samples.json"
    if "--choose" in sys.argv:
        path.write_text(json.dumps(choose(set(json.loads(Path(sys.argv[-1]).read_text(encoding="utf-8")))), indent=0) + "\n", encoding="utf-8")
        return
    llm.TIMEOUT, os.environ["GEMINI_MODEL_2"] = reader.TIMEOUT, ""      # 모델이 섞이지 않게 한다
    items, similar = load(), reader.Similar(load())
    by_id, samples = {it["id"]: it for it in items}, json.loads(path.read_text(encoding="utf-8"))
    todo = [by_id[i] for ids in samples.values() for i in ids if i in by_id]
    results = {"samples": samples, "records": {}, "seconds": [], "texts": {it["id"]: reader._describe(0, it, similar.to(it)) for it in todo}, "near": {it["id"]: [s["id"] for s in similar.to(it)] for it in todo}}
    for turn in range(3):                        # 붐벼서 못 읽은 것은 두 번까지 다시 읽는다
        left = [it for it in todo if it["id"] not in results["records"]]
        for n in range(0, len(left), reader.BATCH):
            start = time.monotonic()
            try:
                results["records"].update(reader.read(left[n:n + reader.BATCH], similar, llm.chat))
                results["seconds"].append(round(time.monotonic() - start, 1))
            except llm.LLMUnavailable as e:
                print("AI 실패:", e, flush=True)
            (HERE / "results.json").write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
            time.sleep(reader.REST)
    print(f"읽음 {len(results['records'])} / {len(todo)}")


if __name__ == "__main__":
    main()
