"""다른 곳에서 만든 질문과 정답(public.json)으로 여러 버전을 같은 문제에 견준다.

python eval/public.py 이름=코드폴더 [이름=코드폴더 ...]      지금 코드는 "지금=."   (필요: GEMINI_API_KEY, 폴더마다 data/)

START=50 처럼 적으면 앞의 50개를 건너뛴다. 하루 한도가 끝나 이튿날 이어서 풀 때 쓴다.
질문을 첫마디로 한 번 말했을 때 화면에 보인 혜택 네 개까지에 정답이 있는지 센다. 정답은 자료에 적힌 것이라 채점하는 AI가 끼지 않는다.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BATCH = 5                    # 이만큼씩 번갈아 푼다. 한도가 중간에 끝나도 모든 버전이 푼 문제가 남는다


def run_version(folder: str, cases: list[dict], wait: float = 1) -> dict:
    exam = HERE / "part.json"
    exam.write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    done = subprocess.run([sys.executable, str(HERE / "public_run.py"), str(exam), str(wait)], capture_output=True, text=True, encoding="utf-8", cwd=folder,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": "", "GEMINI_MODEL_2": "", "GROQ_API_KEY": ""})      # 모델이 섞이지 않게 한다
    exam.unlink()
    print(*done.stdout.splitlines()[:-1], done.stderr[-2000:], sep="\n", flush=True)
    if done.returncode:
        raise SystemExit(f"{folder}: 실행하지 못했다")
    return json.loads(done.stdout.splitlines()[-1])


def save(results: dict) -> None:
    (HERE / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def solve(folders: dict[str, str], cases: list[dict], start: int = 0) -> dict:
    results = {"versions": {name: {} for name in folders}}
    cases = cases[start:]
    for at in range(0, len(cases), BATCH):
        batch = cases[at:at + BATCH]
        for name, folder in folders.items():
            results["versions"][name] |= run_version(folder, batch)
            save(results)
        if any(len(rows) < min(at + BATCH, len(cases)) for rows in results["versions"].values()):
            break
    return results


def score(versions: dict[str, dict], cases: list[dict], source: str = "") -> dict:
    """모든 버전이 푼 문제만 센다. found: 정답이 화면에 있음, first: 첫째가 정답, empty: 아무것도 보이지 않음"""
    both = [c for c in cases if all(c["id"] in rows for rows in versions.values()) and source in ("", c["source"])]
    out = {}
    for name, rows in versions.items():
        marks = [[h[0] in c["answers"] for h in rows[c["id"]]["shown"]] for c in both]
        out[name] = {"questions": len(both), "found": sum(map(any, marks)), "first": sum(m[0] for m in marks if m), "shown": sum(map(len, marks)), "empty": sum(not m for m in marks)}
    return out


def main() -> None:
    cases = json.loads((HERE / "public.json").read_text(encoding="utf-8"))
    results = solve(dict(arg.split("=", 1) for arg in sys.argv[1:]), cases, int(os.environ.get("START") or 0))
    for source in ("", *dict.fromkeys(c["source"] for c in cases)):
        for name, s in score(results["versions"], cases, source).items():
            print(source or "모두", name, s)


if __name__ == "__main__":
    main()
