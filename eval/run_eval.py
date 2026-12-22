"""실제 AI로 평가 문제를 풀고 결과를 results.json 에 저장한다. 채점은 score.py 가 한다.

실행: python eval/run_eval.py <이전 버전 폴더>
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
import understand  # noqa: E402

FIELDS = ("target", "region", "age", "status", "income")
WORK = ("job_seeking", "employee", "college", "pre_founder", "business")
WAITS = (15, 30, 60, 60, 60)          # 무료 한도는 1분 단위라 기다렸다가 다시 부른다
models: dict[str, int] = {}
_real_chat = llm.chat


def patient_chat(messages, **kwargs):
    for wait in (*WAITS, None):
        try:
            text, tokens, model = _real_chat(messages, **kwargs)
            models[model] = models.get(model, 0) + 1
            time.sleep(3)
            return text, tokens, model
        except llm.LLMUnavailable:
            if wait is None:
                raise
            time.sleep(wait)


# ---------- 말에서 조건 뽑기 ----------
def run_extraction(name: str = "extraction.json") -> list[dict]:
    rows = []
    for case in json.loads((HERE / name).read_text(encoding="utf-8")):
        before = conditions.clean_state(case["before"])
        try:
            update = understand.parse(chatbot._gov, case["message"], before, case["asked"], patient_chat)
            rows.append({"id": case["id"], "got": {k: update.state[k] for k in FIELDS}, "intent": update.intent, "dropped": update.dropped,
                         "topic": update.state["topic"], "terms": update.state["terms"]})
        except llm.LLMUnavailable:
            rows.append({"id": case["id"], "got": None})
    return rows


# ---------- 대화 시나리오 ----------
def reply_to(field: str, facts: dict, need: str) -> str | None:
    """봇의 질문에 미리 적어 둔 사실로 답한다. 적어 둔 사실이 없으면 None(건너뛰기)."""
    if field == "topic":
        return need
    if field == "age" and facts["age"]:
        return f"{facts['age'][0]}살이요"
    if field == "region" and facts["region"]:
        return " ".join(facts["region"]).strip() + "요"
    if field == "work":
        known = [conditions.STATUS[name][1] for name in WORK if facts["status"].get(name)]
        return f"{known[0]}이에요" if known else None
    if field == "birth":
        return "임신 중이에요" if facts["status"].get("pregnant") else "출산했어요" if facts["status"].get("newborn") else None
    if field in facts["status"]:
        return "네" if facts["status"][field] else "아니요"
    return None


def run_new(scenario: dict) -> dict:
    """첫마디로 시작해 봇이 묻는 것에만 답하고, 질문이 끝나면 멈춘다."""
    keep = lambda r: {"hits": [[h["id"], h["name"], h["org"]] for h in r["hits"]], "total": r["total"], "loose": r["loose"], "mode": r["mode"]}
    r = first = chatbot.turn({"message": scenario["first"]})
    talk, written = [scenario["first"]], chatbot._spoken_answer
    chatbot._spoken_answer = lambda chat, message, state, names, total, question, plain: (plain, 0)     # 채점에 안 쓰는 문장은 만들지 않는다
    try:
        for _ in range(6):
            if not r["question"]:
                break
            field, state = r["question"]["field"], r["state"]
            answer = reply_to(field, scenario["facts"], scenario["first"])
            talk.append(f"[{field}] {answer or '건너뛰기'}")
            r = (chatbot.turn({"message": answer, "state": state, "asked": field}) if answer
                 else chatbot.turn({"state": {**state, "skipped": [*state["skipped"], field]}}))
    finally:
        chatbot._spoken_answer = written
    return {"id": scenario["id"], "first": keep(first), "last": keep(r), "answer": first["answer"], "talk": talk,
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
    if sys.argv[1] == "--dev":                       # 고치는 동안에는 연습용 문장만 푼다
        rows = {r["id"]: r for r in run_extraction("dev.json")}
        for case in json.loads((HERE / "dev.json").read_text(encoding="utf-8")):
            r = rows[case["id"]]
            right = r["got"] == case["expected"] and bool(r["topic"]) == case["has_topic"]
            print("O" if right else "X", case["message"], "" if right else json.dumps([r, case["expected"]], ensure_ascii=False), r.get("topic"), r.get("terms"))
        print(models)
        return
    scenarios = json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))
    old = subprocess.run([sys.executable, "-c", OLD, sys.argv[1], str(HERE / "scenarios.json")], capture_output=True, text=True, check=True, cwd=sys.argv[1])
    results = {"data_date": chatbot._gov.collected_at[:10], "extraction": run_extraction(), "new": [run_new(s) for s in scenarios],
               "old": json.loads(old.stdout.strip().splitlines()[-1]), "models": models}
    (HERE / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("저장 완료", models)


if __name__ == "__main__":
    main()
