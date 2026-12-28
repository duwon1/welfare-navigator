"""챗봇이 보여 준 혜택을 독립 채점자에게 맡길 채점지를 만들고, 돌아온 판정을 센다. 절차는 README.md 의 "독립 채점"에 있다.

python eval/grade.py make  <결과.json> <문제.json> <폴더>    채점지는 <폴더>/<채점자>/sheet.md, 열쇠는 <폴더>-key.json
python eval/grade.py count <결과.json> <폴더>                 채점자가 적은 <폴더>/<채점자>/votes.json 을 센다
"""
import json
import random
import sys
from pathlib import Path

GUIDE = Path(__file__).parent / "grading-guide.md"
GRADERS, PARTS = "ABC", 2       # 채점자마다 전부 판정한다. 양이 많아 둘로 나눠 맡긴다
DECOYS = 30                     # 몰래 섞는 엉뚱한 혜택. 대충 통과시키는 채점자를 가려낸다
GOOD, BAD = "맞음", "안 맞음"


def shown(results: dict) -> dict[tuple[str, str], None]:
    """새 버전과 지금 사이트가 보여 준 (상황, 혜택). 둘 다 보여 준 것은 한 번만 판정한다."""
    pairs = [(t["id"], h[0]) for t in results["talks"] for h in t["last"]["hits"][:t["last"]["picked"]]]
    return dict.fromkeys(pairs + [(case, h[0]) for case, hits in results.get("current", {}).items() for h in hits])


def describe(item: dict) -> str:
    def one(name: str) -> str:
        return " ".join((item.get(name) or "").split()) or "자료에 없음"
    age = (item.get("cond") or {}).get("age")
    target = "자료에 없음" if item.get("source") == "복지로" else one("target")      # 복지로의 대상 칸은 검색용 주제다
    return (f"{item['name'].strip()} | {item['org']}" + (f" | 나이 {age[0]}~{age[1]}세" if age and tuple(age) != (0, 120) else "")
            + f"\n  - 내용: {one('summary')} / {one('benefit')}\n  - 대상: {target}\n  - 신청: {one('how_to_apply')} | 기한: {one('deadline')}")


def make(results: dict, cases: list[dict], items: dict[str, dict], seed: str, decoys: int = DECOYS) -> tuple[dict[str, str], dict]:
    """채점지와 열쇠. 채점자마다 상황의 순서, 나누는 자리, 혜택의 순서와 번호가 다르다."""
    pairs, said = list(shown(results)), {c["id"]: c for c in cases}
    situations, pick, fake = list(dict.fromkeys(case for case, _ in pairs)), random.Random(f"{seed}-decoys"), {}
    while len(fake) < decoys:
        case, (origin, item) = pick.choice(situations), pick.choice(pairs)
        if case != origin and (case, item) not in pairs:
            fake[case, item] = None
    sheets, key = {}, {}
    for grader in GRADERS:
        mix = random.Random(f"{seed}-{grader}")
        order, numbers = mix.sample(situations, len(situations)), mix.sample(range(1000, 10000), len(pairs) + decoys)
        for part in range(PARTS):
            name, ids = f"{grader}{part + 1}", {}
            blocks = [GUIDE.read_text(encoding="utf-8"), f"기준일: {results.get('data_date', '모름')}"]
            for n, case in enumerate(order[part::PARTS], 1):
                blocks.append(f"\n## 상황 {n}\n{said[case]['full']}\n(처음 한 말: {said[case]['first']})")
                rows = [(item, False) for c, item in pairs if c == case] + [(item, True) for c, item in fake if c == case]
                for item, decoy in mix.sample(rows, len(rows)):
                    number = str(numbers.pop())
                    ids[number] = [case, item, decoy]
                    blocks.append(f"- `{number}` | {describe(items[item])}")
            sheets[name], key[name] = "\n".join(blocks) + "\n", ids
    return sheets, key


def count(results: dict, key: dict, votes: dict) -> dict:
    """셋 모두 '맞음'인 것(all)이 점수다. 둘 이상(most)은 함께 적기만 한다."""
    said, decoys = {}, dict.fromkeys(GRADERS, 0)
    for name, ids in key.items():
        if set(votes[name]) != set(ids) or {x["v"] for x in votes[name].values()} - {GOOD, BAD}:
            raise ValueError(f"{name}: 빠지거나 잘못 적힌 판정이 있다")
        for number, (case, item, decoy) in ids.items():
            good = votes[name][number]["v"] == GOOD
            if decoy:
                decoys[name[0]] += good
            else:
                said.setdefault((case, item), []).append(good)

    def tally(need: int) -> dict:
        def good(case: str, hits: list) -> list[bool]:
            return [sum(said[case, h[0]]) >= need for h in hits]
        rows = [(good(t["id"], t["last"]["hits"][:t["last"]["picked"]]), t["last"]["best"]) for t in results["talks"]]
        top, every = [x for row, best in rows for x in row[:best]], [x for row, _ in rows for x in row]
        site = [(good(case, hits), results.get("current_best", {}).get(case, 0)) for case, hits in results.get("current", {}).items()]
        site_top, site_all = [x for row, best in site for x in row[:best]], [x for row, _ in site for x in row]
        return {"top": (sum(top), len(top)), "shown": (sum(every), len(every)), "situations": (sum(any(row) for row, _ in rows), len(rows)), "site": (sum(site_all), len(site_all)),
                "site_top": (sum(site_top), len(site_top)), "site_situations": (sum(any(row) for row, _ in site), len(site))}
    return {"all": tally(len(GRADERS)), "most": tally(2), "decoys": decoys, "same": (sum(len(set(x)) == 1 for x in said.values()), len(said))}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    mode, results = sys.argv[1], json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    folder = Path(sys.argv[-1])
    where = folder.with_name(folder.name + "-key.json")
    if mode == "make":
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        import gov
        sheets, key = make(results, json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")), {i["id"]: i for i in gov.load_index().items}, seed=folder.name)
        for name, text in sheets.items():
            (folder / name).mkdir(parents=True, exist_ok=True)
            (folder / name / "sheet.md").write_text(text, encoding="utf-8", newline="\n")
            print(name, "항목", len(key[name]))
        where.write_text(json.dumps(key, ensure_ascii=False), encoding="utf-8")
        return
    key = json.loads(where.read_text(encoding="utf-8"))
    got = count(results, key, {name: json.loads((folder / name / "votes.json").read_text(encoding="utf-8")) for name in key})
    print("엉뚱한 혜택을 맞다고 한 수:", got["decoys"], "| 셋이 같은 답: {}/{}".format(*got["same"]))
    for kind, label in (("all", "셋 모두 맞음 (점수)"), ("most", "둘 이상 맞음")):
        print(label, "|", " | ".join(f"{name} {a}/{b} ({a / b:.1%})" if b else f"{name} 없음" for name, (a, b) in zip(("가장 맞는 혜택", "보여 준 혜택", "맞는 혜택이 나온 상황", "앞 버전이 보여 준 혜택", "앞 버전의 가장 맞는 혜택", "앞 버전에서 맞는 혜택이 나온 상황"), got[kind].values())))


if __name__ == "__main__":
    main()
