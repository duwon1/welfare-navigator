"""실제 AI로 평가 문제를 풀고 결과를 results.json 에 저장한다. 채점은 score.py 가 한다.

실행: python eval/run_eval.py <이전 버전 폴더> [talk|extraction]     (무료 한도 때문에 나눠서 돌릴 수 있다)
      python eval/run_eval.py --dev      (고칠 때 쓰는 연습용 문장 dev.json 만)
(필요: GROQ_API_KEY 또는 GEMINI_API_KEY, data/ 의 혜택 자료)
이전 버전 폴더는 커밋 a835e3d 를 꺼낸 곳으로, 같은 혜택 자료를 data/ 에 넣어 둔다.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import chatbot  # noqa: E402
import conditions  # noqa: E402
import limits  # noqa: E402
import llm  # noqa: E402
import questions  # noqa: E402
import understand  # noqa: E402

FIELDS = ("target", "region", "age", "status", "income")
WORK = ("job_seeking", "employee", "college", "pre_founder", "business")
WAITS = (15, 30, 60, 60, 60)          # 무료 한도는 1분 단위라 기다렸다가 다시 부른다
models: dict[str, int] = {}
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


def patient_chat(messages, **kwargs):
    for wait in (*WAITS, None):
        try:
            text, tokens, model = _real_chat(messages, **kwargs)
            models[model] = models.get(model, 0) + 1
            time.sleep(6)        # 무료 한도가 1분에 10번이다
            return text, tokens, model
        except llm.LLMUnavailable as e:
            print("AI 실패:", e, flush=True)
            if wait is None:
                raise OutOfQuota from None      # 하루 한도가 끝났다 → 지금까지 한 것만 저장한다
            time.sleep(wait)


# ---------- 말에서 조건 뽑기 ----------
def load(name: str) -> list[dict]:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def read_message(case: dict) -> dict:
    before = conditions.clean_state(case["before"])
    update = understand.parse(chatbot._gov, case["message"], before, case["asked"], patient_chat)
    return {"id": case["id"], "got": {k: update.state[k] for k in FIELDS}, "intent": update.intent, "dropped": update.dropped,
            "topic": update.state["topic"], "terms": update.state["terms"]}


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


def run_new(scenario: dict) -> dict:
    """첫마디로 시작해 봇이 묻는 것에만 답하고, 질문이 끝나면 멈춘다."""
    keep = lambda r: {"hits": [[h["id"], h["name"], h["org"]] for h in r["hits"]], "total": r["total"], "loose": r["loose"], "mode": r["mode"]}
    r = first = chatbot.turn({"message": scenario["first"]})
    talk = [scenario["first"]]
    for _ in range(6):
        if not r["question"]:
            break
        field, state = r["question"]["field"], r["state"]
        if field == "topic" and len(talk) == 1:              # 무엇을 찾는지 물으면 첫마디를 다시 말한다
            talk.append("[topic] 다시 말하기")
            r = chatbot.turn({"message": scenario["first"], "state": state, "asked": field})
            continue
        known = facts_for(field, scenario["facts"])          # 버튼을 누르거나 조건을 고친 것과 같다 (AI를 부르지 않는다)
        talk.append(f"[{field}] {json.dumps(known, ensure_ascii=False) if known else '건너뛰기'}")
        r = chatbot.turn({"state": questions.apply(state, known or {"skipped": [*state["skipped"], field]})})
    return {"id": scenario["id"], "first": keep(first), "last": keep(r), "talk": talk,
            "state": {k: r["state"][k] for k in (*FIELDS, "topic", "terms")}}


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


def main() -> None:
    llm.chat, limits.DEFAULT_DAILY_LIMIT = patient_chat, 10_000
    chatbot._spoken_answer = lambda chat, message, state, names, total, question, plain: (plain, 0)     # 채점에 안 쓰는 문장은 만들지 않는다
    if sys.argv[1] == "--dev":                       # 고치는 동안에는 연습용 문장만 푼다
        cases = load("dev.json")
        for case, r in zip(cases, as_far_as_possible(read_message, cases)):
            right = r["got"] == case["expected"] and bool(r["topic"]) == case["has_topic"]
            print("O" if right else "X", case["message"], "" if right else json.dumps([r, case["expected"]], ensure_ascii=False), r["topic"], r["terms"])
        print(models)
        return
    part = sys.argv[2] if len(sys.argv) > 2 else ""
    results = {"data_date": chatbot._gov.collected_at[:10]}
    if part != "extraction":
        results["new"] = as_far_as_possible(run_new, load("scenarios.json"))
        old = subprocess.run([sys.executable, "-c", OLD, sys.argv[1], str(HERE / "scenarios.json")], capture_output=True, text=True, check=True, cwd=sys.argv[1])
        results["old"] = json.loads(old.stdout.strip().splitlines()[-1])
    if part != "talk":
        results["extraction"] = as_far_as_possible(read_message, load("extraction.json"))
    results["models"] = models
    (HERE / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("저장 완료", models)


if __name__ == "__main__":
    main()
