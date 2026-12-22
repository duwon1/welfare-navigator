"""실제 AI로 평가 문제를 풀고 결과를 results.json 에 저장한다. 채점은 score.py 가 한다.

실행: python eval/run_eval.py <처음 버전 폴더> <고르기 전 버전 폴더> [talk|extraction]     (무료 한도 때문에 나눠서 돌릴 수 있다)
      python eval/run_eval.py --dev      (고칠 때 쓰는 연습용 문장 dev.json 만)
(필요: GEMINI_API_KEY, 처음 버전이 쓰는 GROQ_API_KEY, data/ 의 혜택 자료)
처음 버전은 커밋 a835e3d, 고르기 전 버전은 9fe571c 를 꺼낸 폴더이고, 같은 혜택 자료를 data/ 에 넣어 둔다.
"""
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import chatbot  # noqa: E402
import conditions  # noqa: E402
import gov  # noqa: E402
import limits  # noqa: E402
import llm  # noqa: E402
import questions  # noqa: E402
import understand  # noqa: E402

FIELDS = ("target", "region", "age", "status", "income")
WORK = ("job_seeking", "employee", "college", "pre_founder", "business")
WAITS = (15, 30, 60, 60, 60)          # 무료 한도는 1분 단위라 기다렸다가 다시 부른다
models: dict[str, int] = {}
waited = 0.0                          # 한도 때문에 기다린 시간. 답이 걸린 시간에서 뺀다
seconds: dict[str, list[float]] = {"message": [], "button": []}
retries = 0                           # AI의 답을 읽지 못해 다시 물은 횟수
_real_chat = llm.chat


class OutOfQuota(Exception):
    pass


def as_far_as_possible(solve, cases: list[dict]) -> list[dict]:
    rows = []
    for case in cases:
        try:
            rows.append(solve(case))
        except OutOfQuota:
            print(f"한도가 끝나 {len(rows)} / {len(cases)}개에서 멈춤")
            break
    return rows


def pause(sec: float) -> None:
    global waited
    waited += sec
    time.sleep(sec)


def patient_chat(messages, **kwargs):
    for wait in (*WAITS, None):
        try:
            text, tokens, model = _real_chat(messages, **kwargs)
            models[model] = models.get(model, 0) + 1
            pause(6)             # 무료 한도가 1분에 10번이다
            return text, tokens, model
        except llm.LLMUnavailable as e:
            print("AI 실패:", e, flush=True)
            if wait is None:
                raise OutOfQuota from None      # 하루 한도가 끝났다 → 지금까지 한 것만 저장한다
            pause(wait)


# ---------- 말에서 조건 뽑기 ----------
def load(name: str) -> list[dict]:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def read_message(case: dict) -> dict:
    before = conditions.clean_state(case["before"])
    update = understand.parse(chatbot._gov, case["message"], before, case["asked"], patient_chat)
    return {"id": case["id"], "got": {k: update.state[k] for k in FIELDS}, "intent": update.intent, "dropped": update.dropped,
            "topic": update.state["topic"], "terms": update.state["terms"], "names": update.state["names"]}


# ---------- 대화 시나리오 ----------
def facts_for(field: str, facts: dict) -> dict | None:
    """봇이 물은 것에 대해 미리 적어 둔 사실. 없으면 None(건너뛰기)."""
    if field == "topic":
        return None
    if field in ("age", "region"):
        return {field: facts[field]} if facts[field] else None
    names = {"work": WORK, "birth": ("pregnant", "newborn")}.get(field, (field,))
    known = {name: facts["status"][name] for name in names if name in facts["status"]}
    return {"status": known} if known else None


def turn(data: dict) -> dict:
    """화면처럼 한 번 묻고 걸린 시간을 잰다. 답을 읽지 못해 다시 시도하라고 하면 두 번까지 다시 묻는다."""
    global retries
    for _ in range(3):
        start = time.perf_counter() - waited
        r = chatbot.turn(data)
        if r["mode"] != "unavailable":
            break
        retries += 1
    seconds["message" if data.get("message") else "button"].append(time.perf_counter() - waited - start)
    return r


def run_new(scenario: dict) -> dict:
    """첫마디로 시작해 봇이 묻는 것에만 답하고, 질문이 끝나면 멈춘다. 고른 혜택이 없으면 화면에 대신 보이는 혜택을 센다."""
    keep = lambda r: {"hits": [[h["id"], h["name"], h["org"]] for h in r["hits"] or r["others"]], "picked": len(r["hits"]),
                      "total": r["total"], "loose": r["loose"], "mode": r["mode"]}
    r = first = turn({"message": scenario["first"]})
    talk = [scenario["first"]]
    for _ in range(6):
        if not r["question"]:
            break
        field, state = r["question"]["field"], r["state"]
        if field == "topic" and len(talk) == 1:              # 무엇을 찾는지 물으면 첫마디를 다시 말한다
            talk.append("[topic] 다시 말하기")
            r = turn({"message": scenario["first"], "state": state, "asked": field})
            continue
        known = facts_for(field, scenario["facts"])          # 버튼을 누르거나 조건을 고친 것과 같다
        talk.append(f"[{field}] {json.dumps(known, ensure_ascii=False) if known else '건너뛰기'}")
        r = turn({"state": questions.apply(state, known or {"skipped": [*state["skipped"], field]})})
    return {"id": scenario["id"], "first": keep(first), "last": keep(r), "talk": talk,
            "state": {k: r["state"][k] for k in (*FIELDS, "topic", "terms", "names")}}


OLD = """
import json, sys, time
sys.path.insert(0, sys.argv[1])
import chatbot, llm
out = {}
for s in json.load(open(sys.argv[2], encoding="utf-8")):
    hits = chatbot._retrieve(s["full"])
    if not hits:
        for wait in (15, 30, 60, 60, 0):
            hits, _, ok = chatbot._llm_pick(s["full"])
            if ok:
                break
            time.sleep(wait)
    out[s["id"]] = [["", h["name"], h.get("org") or "샘플"] for h in hits]
print(json.dumps(out))
"""
# 고르기 전 버전은 그 버전의 평가 코드로 돌린다. 채점에 안 쓰는 문장은 만들지 않고, 다시 묻는 횟수는 새 버전과 같다
CURRENT = """
import json, sys
sys.path[:0] = [sys.argv[1], sys.argv[1] + "/eval"]
import run_eval, chatbot, limits, llm
llm.chat, limits.DEFAULT_DAILY_LIMIT = run_eval.patient_chat, 10_000
chatbot._spoken_answer = lambda chat, message, state, names, total, question, plain: (plain, 0)
once, retries = chatbot.turn, 0
def turn(data):
    global retries
    for _ in range(3):
        r = once(data)
        if r["mode"] != "unavailable":
            break
        retries += 1
    return r
chatbot.turn = turn
rows = run_eval.as_far_as_possible(run_eval.run_new, json.load(open(sys.argv[2], encoding="utf-8")))
print(json.dumps({"shown": {r["id"]: r["last"]["hits"] for r in rows}, "retries": retries}))
"""


def run_version(code: str, folder: str, **env) -> dict:
    """다른 버전을 따로 띄워 마지막 줄의 JSON을 받는다. 실패하면 이유를 보여 주고 빈 결과를 돌려준다 (다른 버전의 결과는 남긴다)."""
    done = subprocess.run([sys.executable, "-c", code, folder, str(HERE / "scenarios2.json")], capture_output=True, text=True,
                          encoding="utf-8", cwd=folder, env={**os.environ, "PYTHONIOENCODING": "utf-8", **env})
    print(*[line for line in done.stdout.splitlines()[:-1]], done.stderr[-2000:], sep="\n")
    return {} if done.returncode else json.loads(done.stdout.strip().splitlines()[-1])


def save(results: dict) -> None:
    """한 부분이 끝날 때마다 저장한다. 뒤에서 실패해도 AI 한도를 쓴 결과를 잃지 않게 한다."""
    results["models"] = models
    (HERE / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def with_ids(shown: dict) -> dict:
    """처음 버전은 id를 남기지 않으므로 이름과 기관으로 찾는다. 자료에 없는 것은 직접 정리한 샘플이다."""
    known = {}
    for item in chatbot._gov.items:
        known.setdefault(gov._loose_key(item), item["id"])
    find = lambda name, org: next((known[k] for t in ("중앙행정기관", "") if (k := gov._loose_key({"name": name, "org": org, "org_type": t})) in known), "샘플:" + name)
    return {case: [[i or find(name, org), name, org] for i, name, org in hits] for case, hits in shown.items()}


def main() -> None:
    llm.chat, limits.DEFAULT_DAILY_LIMIT = patient_chat, 10_000
    if sys.argv[1] == "--dev":                       # 고치는 동안에는 연습용 문장만 푼다
        cases = load("dev.json")
        for case, r in zip(cases, as_far_as_possible(read_message, cases)):
            right = r["got"] == case["expected"] and bool(r["topic"]) == case["has_topic"]
            print("O" if right else "X", case["message"], "" if right else json.dumps([r, case["expected"]], ensure_ascii=False), r["topic"], r["terms"], r["names"])
        print(models)
        return
    groq = os.environ.pop("GROQ_API_KEY", "")        # 모델이 섞이지 않게 Groq는 처음 버전에만 준다 (그 버전의 Gemini 모델은 종료됐다)
    part = sys.argv[3] if len(sys.argv) > 3 else ""
    results = {"data_date": chatbot._gov.collected_at[:10]}
    if part != "extraction":
        rows = results["talks"] = as_far_as_possible(run_new, load("scenarios2.json"))
        results["new"] = {r["id"]: r["last"]["hits"] for r in rows}
        results["seconds"] = {k: {"count": len(v), "median": round(statistics.median(v), 2), "max": round(max(v), 2)} for k, v in seconds.items() if v}
        results["retries"] = {"new": retries}
        save(results)
        current = run_version(CURRENT, sys.argv[2])
        results["current"], results["retries"]["current"] = current.get("shown", {}), current.get("retries")
        save(results)
        results["old"] = with_ids(run_version(OLD, sys.argv[1], GROQ_API_KEY=groq, GEMINI_API_KEY=""))
        save(results)
    if part != "talk":
        results["extraction"] = as_far_as_possible(read_message, load("extraction.json"))
    save(results)
    print("저장 완료", models)
    if part != "extraction" and not (results["current"] and results["old"]):
        sys.exit("다른 버전의 결과가 비어 있음")


if __name__ == "__main__":
    main()
