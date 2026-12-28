"""공개 문제에서 버전들이 보여 준 혜택이 도움이 되는지 독립 채점한다. 절차는 README.md 의 "독립 채점"과 같다.

python eval/public_grade.py make  <폴더> <결과.json> [<결과.json> ...]    모든 버전의 혜택을 한 채점지에 섞는다. 어느 버전 것인지는 적지 않는다
python eval/public_grade.py count <폴더> <결과.json> [<결과.json> ...]    버전마다 따로 세고, 판정을 <폴더>-votes.json 에 모은다
python eval/public_grade.py score eval/results/public-votes.json eval/results/public.json    저장해 둔 판정으로 다시 센다
결과가 여럿이면(한도 때문에 이틀에 나눠 풀었으면) 합친다.
"""
import json
import sys
from pathlib import Path

import grade
import public

HERE = Path(__file__).resolve().parent


def merge(paths: list[str]) -> dict:
    versions = {}
    for path in paths:
        for name, rows in json.loads(Path(path).read_text(encoding="utf-8"))["versions"].items():
            versions[name] = {**rows, **versions.get(name, {})}
    return versions


def solved(versions: dict, cases: list[dict]) -> list[dict]:
    return [c for c in cases if all(c["id"] in rows for rows in versions.values())]


def for_sheets(versions: dict, cases: list[dict], date: str) -> tuple[dict, list[dict]]:
    """grade.py 가 읽는 모양. 상황에는 질문의 원문만 적는다."""
    both = solved(versions, cases)
    union = {c["id"]: list({h[0]: h for rows in versions.values() for h in rows[c["id"]]["shown"]}.values()) for c in both}
    return {"data_date": date, "talks": [], "current": union}, [{**c, "full": c["q"], "first": c["q"]} for c in both]


def read_votes(folder: Path, key: dict) -> dict:
    said = {}
    for name, ids in key.items():
        votes = json.loads((folder / name / "votes.json").read_text(encoding="utf-8"))
        for number, (case, item, decoy) in ids.items():
            if not decoy:
                said.setdefault((case, item), []).append(votes[number]["v"] == grade.GOOD)
    return said


def from_saved(votes: list[dict]) -> dict:
    return {(v["question"], v["id"]): [one == grade.GOOD for one in v["votes"]] for v in votes}


def report(versions: dict, cases: list[dict], said: dict) -> None:
    found = public.score(versions, cases)
    for name, got in count(versions, cases, said).items():
        print(name, found[name], got)


def count(versions: dict, cases: list[dict], said: dict) -> dict:
    """셋 모두 맞다고 한 것만 맞은 것이다. top: 맨 위 혜택, shown: 보여 준 혜택, helped: 맞는 혜택이 하나라도 나온 질문"""
    out = {}
    for name, rows in versions.items():
        marks = [[all(said[c["id"], h[0]]) for h in rows[c["id"]]["shown"]] for c in solved(versions, cases)]
        out[name] = {"questions": len(marks), "top": (sum(m[0] for m in marks if m), sum(map(bool, marks))), "shown": (sum(map(sum, marks)), sum(map(len, marks))), "helped": sum(map(any, marks))}
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    mode, folder, versions = sys.argv[1], Path(sys.argv[2]), merge(sys.argv[3:])
    where, cases = folder.with_name(folder.name + "-key.json"), json.loads((HERE / "public.json").read_text(encoding="utf-8"))
    if mode == "score":
        return report(versions, cases, from_saved(json.loads(folder.read_text(encoding="utf-8"))))
    if mode == "make":
        sys.path.insert(0, str(HERE.parent))
        import gov
        index = gov.load_index()
        raw = {i["id"]: i for f in HERE.parent.glob("data/*_services.json") for i in json.loads(f.read_text(encoding="utf-8"))["items"]}      # 지금은 하나로 합쳐진 혜택도 예전 버전은 보여 준다
        merged, asked = for_sheets(versions, cases, index.collected_at[:10])
        sheets, key = grade.make(merged, asked, raw | {i["id"]: i for i in index.items}, seed=folder.name)
        for name, text in sheets.items():
            (folder / name).mkdir(parents=True, exist_ok=True)
            (folder / name / "sheet.md").write_text(text, encoding="utf-8", newline="\n")
            print(name, "항목", len(key[name]))
        where.write_text(json.dumps(key, ensure_ascii=False), encoding="utf-8")
        return
    key = json.loads(where.read_text(encoding="utf-8"))
    votes = {name: json.loads((folder / name / "votes.json").read_text(encoding="utf-8")) for name in key}
    merged, _ = for_sheets(versions, cases, "")
    checked = grade.count(merged, key, votes)      # 빠진 판정이 있으면 여기서 멈춘다
    print("엉뚱한 혜택을 맞다고 한 수:", checked["decoys"], "| 셋이 같은 답: {}/{}".format(*checked["same"]))
    report(versions, cases, read_votes(folder, key))
    kept = {}
    for name, ids in key.items():
        for number, (case, item, decoy) in ids.items():
            if not decoy:
                one = kept.setdefault((case, item), {"question": case, "id": item, "votes": [], "why": []})
                one["votes"].append(votes[name][number]["v"])
                one["why"].append(votes[name][number]["why"])
    folder.with_name(folder.name + "-votes.json").write_text("[\n" + ",\n".join(" " + json.dumps(one, ensure_ascii=False) for one in kept.values()) + "\n]\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
