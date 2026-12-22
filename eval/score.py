"""세 버전이 보여 준 혜택을 정답과 비교한다. 정답(answers)에 없는 혜택은 틀린 것으로 센다.

실행: python eval/score.py <결과.json>      (run_eval.py 가 만든 results.json, 정답은 scenarios2.json)
"""
import json
import sys
from pathlib import Path

VERSIONS = {"old": "처음 버전", "current": "고르기 전", "new": "AI가 고르기"}


def common(results: dict, cases: list[dict]) -> list[dict]:
    """모든 버전이 끝까지 푼 상황만 비교한다."""
    return [c for c in cases if all(c["id"] in results[v] for v in VERSIONS)]


def score(shown: dict[str, list], cases: list[dict]) -> dict:
    good = {c["id"]: sum(hit[0] in {a["id"] for a in c["answers"]} for hit in shown[c["id"]]) for c in cases}
    return {"situations": len(cases), "with_answer": sum(n > 0 for n in good.values()), "shown": sum(len(shown[c["id"]]) for c in cases),
            "good": sum(good.values()), "misses": [case for case, n in good.items() if not n]}


def main() -> None:
    results = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    cases = common(results, json.loads((Path(__file__).parent / "scenarios2.json").read_text(encoding="utf-8")))
    for version, label in VERSIONS.items():
        s = score(results[version], cases)
        print(f"{label}: 정답이 나온 상황 {s['with_answer']}/{s['situations']}, 보여 준 {s['shown']}개 중 정답 {s['good']}개"
              f" ({s['good'] / (s['shown'] or 1):.0%}), 상황당 정답 {s['good'] / (len(cases) or 1):.2f}개, 정답이 없는 상황 {', '.join(s['misses']) or '없음'}")


if __name__ == "__main__":
    main()
