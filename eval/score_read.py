"""혜택 글 읽기 시험 채점. 채점 방법은 결과를 보기 전에 정했다.

실행: python eval/score_read.py <results.json> <정답 폴더> <예전 코드 폴더> [practice|exam]
정답 폴더에는 칸마다 AI 둘이 원문만 읽고 따로 적은 <칸>_1.json, <칸>_2.json 과, 갈린 것을 셋째가 정한 <칸>_3.json(있으면)이 있다.
끝까지 갈린 것(either, unsure)은 맞고 틀림을 세지 않는다. 소득이 '몇 % 초과'만 적혔으면([150, null]) 읽지 않는 것이 맞다. 예전 코드는 낱말 규칙으로 읽던 버전이다.
"""
import json
import subprocess
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import conditions  # noqa: E402
import facts  # noqa: E402
import gov  # noqa: E402
import reader  # noqa: E402
from regions import SIDO_ALIASES  # noqa: E402

TODAY = date(2026, 12, 24)
SKIP = {"either", "unsure", "unclear"}


def old_rules(folder: str) -> dict[str, dict]:
    """예전 규칙이 같은 혜택을 어떻게 읽는지. 예전 코드를 따로 띄워 묻는다."""
    code = """
import json, sys
from datetime import date
sys.path.insert(0, sys.argv[1])
import cards, conditions, gov
index = gov.load_index(); on = date(2026, 12, 24); out = {}
for it in index.items:
    a = cards.amount(it)
    out[it["id"]] = {"amount": a, "closed": cards.is_closed(it, on), "income": it["income_limit"], "org_type": it["org_type"], "org": it["org"], "places": it["places"]}
print(json.dumps(out))
"""
    done = subprocess.run([sys.executable, "-c", code, folder], capture_output=True, text=True, cwd=folder, check=True)
    return json.loads(done.stdout.splitlines()[-1])


def same_words(answer):
    """'1회'와 '기타'는 카드에 똑같이 '지원 금액'으로 나오므로 같은 답이다. '전남광주'는 자료에서 광주와 전남이 합쳐진 이름이다"""
    if isinstance(answer, list) and answer[0] == "전남광주":
        return ["전남", answer[1]]
    return {**answer, "per": "기타"} if isinstance(answer, dict) and answer.get("per") == "1회" else answer


def answers(folder: Path, name: str) -> dict:
    load = lambda path: {i: same_words(a) for i, a in json.loads(path.read_text(encoding="utf-8")).items()} if path.exists() else {}
    one, two, third = (load(folder / f"{name}_{n}.json") for n in (1, 2, 3))
    return {i: one[i] if one[i] == two.get(i) else third.get(i, "unsure") for i in one}


def skipped(answer) -> bool:
    return isinstance(answer, str) and answer in SKIP


def money(shown: dict | None, key) -> str:
    """카드에 나온 금액과 얼마마다가 모두 맞아야 맞음"""
    if not isinstance(key, dict):
        return "틀리게 보임" if shown else "안 보이는 것이 맞음"
    if not shown:
        return "못 보여 줌"
    per = facts.PER[key["per"]]
    words = shown["label"].split()
    right_per = (per in words or (per and shown["label"].startswith(per))) if per else not any(w and w in words for w in facts.PER.values())
    return "틀리게 보임" if shown["value"] != facts._won(key["won"]) else "맞음" if right_per else "얼마마다가 틀림"


def region(judge, item: dict, key) -> str:
    """그 지역 사람에게는 맞고 다른 지역 사람에게는 맞지 않아야 한다. 전국 혜택은 누구에게나 열려 있어야 한다"""
    ask = lambda place: judge(item, {"region": place})
    if key == "nationwide":
        return "맞음" if ask(["경기도", "부천시"]) == ask(["제주특별자치도", "제주시"]) == "open" else "없는 제한을 만듦"
    here, there = [SIDO_ALIASES[key[0]], key[1]], ["제주특별자치도", "제주시"] if key[0] != "제주" else ["경기도", "부천시"]
    return "맞음" if ask(here) == "match" and ask(there) != "match" else "제한을 놓침" if ask(here) == "open" else "지역이 틀리거나 모름"


def main() -> None:
    results, folder, old = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2]), old_rules(sys.argv[3])
    results = results[sys.argv[4]] if len(sys.argv) > 4 else results
    raw = {it["id"]: {**it, "source": source} for name, source in reader.SOURCES for it in json.loads((reader.DATA / name).read_text(encoding="utf-8"))["items"]}
    cities = gov.cities(list(raw.values()))

    def read(i: str) -> dict:
        """AI에게 보여 준 글 그대로에 대고 검사한다. PC의 자료는 내용이 300자에서 잘려 있다"""
        text = results["texts"][i].split("\n[같은 기관의 비슷한 이름]")[0]
        item = {**raw[i], "name": text, "summary": "", "target": "", "benefit": "", "deadline": ""}
        return facts.check(item, results["records"].get(i), cities)

    for name in results["samples"]:
        keys = {i: k for i, k in answers(folder, name).items() if i in results["texts"] and i in raw}
        rows, before = {}, {}
        for i, key in keys.items():
            if skipped(key):
                continue
            new, was = read(i), old.get(i)
            if name == "money":
                rows[i], before[i] = money(new["amount"], key), money(was and was["amount"], key) if was else "못 보여 줌" if isinstance(key, dict) else "안 보이는 것이 맞음"
            elif name == "period":
                closed = new["stopped"] or bool(new["last_day"] and new["last_day"] < TODAY.isoformat())
                judge = lambda said: "맞음" if said == key else "끝났는데 놓침" if key else "열렸는데 끝났다고 함"
                rows[i], before[i] = judge(closed), judge(bool(was and was["closed"]))
            elif name == "income":
                want = (key if None not in key else None) if isinstance(key, list) else [0, facts.BASIC_LIMITS[key]] if key in facts.BASIC_LIMITS else None
                judge = lambda said: "맞음" if said == want else "못 읽음" if said is None else "틀림"
                rows[i], before[i] = judge(new["income"]), judge([0, was["income"]] if was and was["income"] else None)
            elif name == "area":
                rows[i] = region(conditions.judge_region, {**raw[i], "facts": new}, key)
                before[i] = old_region(was, key) if was else "지역이 틀리거나 모름"
            else:
                near = results["near"][i]
                want = near[key - 1] if key else ""
                rows[i] = "맞음" if new["same"] == want else "다른 것을 같다고 함" if new["same"] else "같은 것을 놓침"
                before[i] = "맞음" if (i not in old) == bool(key) else "다른 것을 같다고 함" if not key else "같은 것을 놓침"      # 예전에는 합친 혜택이 목록에서 사라졌다
        print(f"\n== {name}: 채점 {len(rows)}개, 갈려서 뺀 것 {len(keys) - len(rows)}개")
        print("  예전 규칙", dict(Counter(before.values()).most_common()))
        print("  AI       ", dict(Counter(rows.values()).most_common()))
        for i, verdict in rows.items():
            if verdict not in ("맞음", "안 보이는 것이 맞음", "못 보여 줌", "못 읽음", "같은 것을 놓침"):
                print("   ", verdict, i, raw[i]["name"][:30], "| 정답", json.dumps(keys[i], ensure_ascii=False), "| AI", json.dumps(results["records"].get(i, {}).get(name), ensure_ascii=False)[:260])


def old_region(was: dict, key) -> str:
    """예전 코드의 conditions.judge_region 과 같은 셈"""
    def judge(place: list[str]) -> str:
        if was["org_type"] in ("시군구", "광역시도"):
            sido, _, sigungu = was["org"].partition(" ")
            return "mismatch" if sido != place[0] else "match" if not sigungu or sigungu == place[1] else "unknown" if not place[1] else "mismatch"
        if not was["places"]:
            return "open"
        sidos, cities = [p for p in was["places"] if p in SIDO_ALIASES], [p for p in was["places"] if p not in SIDO_ALIASES]
        near = (not sidos or any(SIDO_ALIASES[p] == place[0] for p in sidos)) and (not cities or any(place[1].startswith(p) for p in cities))
        return "match" if near else "unknown"
    return region(lambda _, state: judge(state["region"]), {}, key)


if __name__ == "__main__":
    main()
