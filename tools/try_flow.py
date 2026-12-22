"""실제 데이터로 거르기·질문 고르기를 눈으로 확인한다. AI와 키를 쓰지 않는다. (먼저 python collect.py)"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import conditions  # noqa: E402
import gov  # noqa: E402
import matcher  # noqa: E402
import questions  # noqa: E402

BUCHEON = ["경기도", "부천시"]
CASES = [
    ("월세만 말함", {"topic": "월세"}),
    ("부천 청년 월세", {"topic": "월세", "region": BUCHEON, "age": [28, 28]}),
    ("부천 구직자", {"topic": "취업", "region": BUCHEON, "status": {"job_seeking": True}}),
    ("70세 어머니 의료비", {"target": "parent", "topic": "의료비", "age": [70, 70]}),
    ("35세 부모, 아기", {"topic": "출산 육아", "age": [35, 35], "region": BUCHEON}),
    ("찾는 내용 없음", {"region": BUCHEON, "age": [28, 28]}),
    ("찾는 내용 건너뜀", {"region": BUCHEON, "age": [28, 28], "skipped": ["topic"]}),
    ("바꿔 말한 표현", {"topic": "회사에서 잘렸어요", "terms": ["실업급여", "실직"]}),
]


def main() -> None:
    start = time.perf_counter()
    index = gov.load_index()
    print(f"혜택 {index.n:,}건, 불러오기 {time.perf_counter() - start:.1f}초")
    for title, raw in CASES:
        state = conditions.clean_state(raw)
        start = time.perf_counter()
        hits = matcher.rank(index, state)
        question = questions.choose(index, state)
        ms = (time.perf_counter() - start) * 1000
        print(f"\n[{title}] 후보 {len(hits):,}개, {ms:.0f}ms")
        for h in hits[:6]:
            it = index.items[h.idx]
            print(f"  {h.score:5.1f} {it['name']} / {it['org']} / {(it.get('cond') or {}).get('age')} / {h.judged}")
        print("  질문:", f"{question.field} (평균 {question.change:.1f}개 바뀜)" if question else "없음")


if __name__ == "__main__":
    main()
