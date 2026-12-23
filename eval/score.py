"""버전마다 보여 준 혜택을 정답과 비교한다. 정답(answers)에 없는 혜택은 틀린 것으로 센다.

실행: python eval/score.py <결과.json> [문제.json]      (run_eval.py 가 만든 results.json. 문제와 정답은 따로 적지 않으면 scenarios3.json)
"""
import json
import sys
from pathlib import Path

VERSIONS = {"old": "처음 버전", "current": "고치기 전", "new": "새 버전"}


def common(results: dict, cases: list[dict]) -> list[dict]:
    """모든 버전이 끝까지 푼 상황만 비교한다."""
    return [c for c in cases if all(c["id"] in results[v] for v in VERSIONS if v in results)]


def score(shown: dict[str, list], cases: list[dict]) -> dict:
    good = {c["id"]: sum(hit[0] in {a["id"] for a in c["answers"]} for hit in shown[c["id"]]) for c in cases}
    return {"situations": len(cases), "with_answer": sum(n > 0 for n in good.values()), "shown": sum(len(shown[c["id"]]) for c in cases),
            "good": sum(good.values()), "misses": [case for case, n in good.items() if not n]}


def sections(talks: list[dict], cases: list[dict]) -> dict:
    """'가장 맞는 혜택'(앞의 best개)과 '함께 살펴볼 혜택'을 따로 센다. 고른 것이 없어 대신 보인 검색 결과는 세지 않는다."""
    answers = {c["id"]: {a["id"] for a in c["answers"]} for c in cases}
    rows = [([hit[0] in answers[t["id"]] for hit in t["last"]["hits"][:t["last"]["picked"]]], t["last"]) for t in talks if t["id"] in answers]
    top, below = [good[:last["best"]] for good, last in rows], [good[last["best"]:] for good, last in rows]
    return {"top_shown": sum(map(len, top)), "top_good": sum(map(sum, top)), "with_top_answer": sum(map(any, top)), "empty_top": sum(not t for t in top),
            "below_shown": sum(map(len, below)), "below_good": sum(map(sum, below)), "with_answer": sum(any(good) for good, _ in rows),
            "unchecked": sum(not last["checked"] for _, last in rows)}


def main() -> None:
    results = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    exam = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).parent / "scenarios3.json"
    cases = common(results, json.loads(exam.read_text(encoding="utf-8")))
    for version, label in VERSIONS.items():
        if version not in results:
            continue
        s = score(results[version], cases)
        print(f"{label}: 정답이 나온 상황 {s['with_answer']}/{s['situations']}, 보여 준 {s['shown']}개 중 정답 {s['good']}개"
              f" ({s['good'] / (s['shown'] or 1):.0%}), 상황당 정답 {s['good'] / (len(cases) or 1):.2f}개, 정답이 없는 상황 {', '.join(s['misses']) or '없음'}")
    talks = [t for t in results.get("talks", []) if "best" in t["last"] and t["id"] in {c["id"] for c in cases}]
    if talks:
        s = sections(talks, cases)
        print(f"새 버전의 두 칸: 가장 맞는 혜택 {s['top_shown']}개 중 정답 {s['top_good']}개 ({s['top_good'] / (s['top_shown'] or 1):.0%}), 위 칸에 정답이 있는 상황 {s['with_top_answer']}/{len(talks)},"
              f" 위 칸이 빈 상황 {s['empty_top']} | 함께 살펴볼 혜택 {s['below_shown']}개 중 정답 {s['below_good']}개 | 두 칸 가운데 정답이 있는 상황 {s['with_answer']} | 확인하지 못한 상황 {s['unchecked']}")


if __name__ == "__main__":
    main()
