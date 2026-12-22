"""정부24 지원조건이 얼마나 채워져 있는지 센다. 혜택 내용이나 키는 출력하지 않는다.

실행: python tools/condition_stats.py   (필요: DATA_GO_KR_KEY)
"""
import os
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import collect  # noqa: E402

GROUPS = {
    "성별": ["JA0101", "JA0102"],
    "소득": ["JA0201", "JA0202", "JA0203", "JA0204", "JA0205"],
    "하는 일·생애": ["JA0301", "JA0302", "JA0303", "JA0313", "JA0314", "JA0315", "JA0316", "JA0317", "JA0318", "JA0319",
                 "JA0320", "JA0322", "JA0326", "JA0327", "JA0328", "JA0329", "JA0330"],
    "가구": ["JA0401", "JA0402", "JA0403", "JA0404", "JA0410", "JA0411", "JA0412", "JA0413", "JA0414"],
    "사업자": ["JA1101", "JA1102", "JA1103", "JA1201", "JA1202", "JA1299"],
    "기관·기업": ["JA2101", "JA2102", "JA2103", "JA2201", "JA2202", "JA2203", "JA2299"],
}


def main() -> int:
    key = os.getenv("DATA_GO_KR_KEY", "").strip()
    rows, page = [], 1
    try:
        while True:
            body = collect.fetch_page(key, page, collect.CONDITIONS_URL)
            rows += body.get("data", [])
            if not body.get("data") or len(rows) >= (body.get("totalCount") or 0):
                break
            page += 1
    except Exception as e:                       # 요청 주소에 든 키가 나오지 않게 종류만 알린다
        print(f"받지 못했습니다: {type(e).__name__}")
        return 1
    n = len(rows)
    if not n:
        print("받은 조건이 없습니다")
        return 1

    def pct(count: int) -> str:
        return f"{count:,}건 ({count / n:.1%})"

    print(f"전체 {n:,}건")
    ages = [(r.get("JA0110"), r.get("JA0111")) for r in rows]
    print("나이 칸이 하나라도 있음:", pct(sum(a is not None or b is not None for a, b in ages)))
    parsed = [collect.parse_conditions(r) for r in rows]
    known = [p["age"] for p in parsed if p["age"]]
    print("나이를 알 수 있음:", pct(len(known)))
    print("  그중 사실상 전 연령(0~1세부터 99세 이상까지):", pct(sum(a <= 1 and b >= 99 for a, b in known)))
    print("  흔한 범위:", Counter(map(tuple, known)).most_common(12))
    print("Y가 아닌 값:", Counter(repr(v) for r in rows for k, v in r.items()
                              if k.startswith("JA") and k not in ("JA0110", "JA0111") and v != "Y").most_common(8))
    for name, codes in GROUPS.items():
        on = [set(p["flags"]) & set(codes) for p in parsed]
        print(f"\n[{name}] 하나라도 켜짐: {pct(sum(bool(o) for o in on))}, 모두 켜짐: {pct(sum(len(o) == len(codes) for o in on))}, "
              f"하나만 켜짐: {pct(sum(len(o) == 1 for o in on))}")
        print("  켜진 개수별:", sorted(Counter(map(len, on)).items()))
        print("  코드별:", {c: sum(c in o for o in on) for c in codes})
    return 0


if __name__ == "__main__":
    sys.exit(main())
