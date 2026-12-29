"""실제 AI로 평가 문제를 풀고 결과를 results.json 에 저장한다. 채점은 score.py 가 한다.

실행: python eval/run_eval.py <고치기 전 버전 폴더> [talk|extraction]     (무료 한도 때문에 나눠서 돌릴 수 있다)
      python eval/run_eval.py --dev           (고칠 때 쓰는 연습용 문장 dev.json 만)
      python eval/run_eval.py --practice      (고칠 때 쓰는 연습용 상황 scenarios5.json 만)
      python eval/run_eval.py --income        (가족 수와 소득을 말하는 문장 income.json 만)
      python eval/run_eval.py --words         (알아듣기 새 문장 words.json 과 화면의 혜택에 대한 질문 card_questions.json)
      python eval/run_eval.py --parts income household extraction words closed closed2      (적은 부분만 차례로. 고치기 전 버전의 폴더에서도 돌릴 수 있다)
(필요: GEMINI_API_KEY, data/ 의 혜택 자료)
고치기 전 버전은 커밋 22168e0 을 꺼낸 폴더이고, 같은 혜택 자료를 data/ 에 넣어 둔다. results/ 의 앞선 결과는 그때의 평가 코드로 만들었다.
"""
import json
import os
import re
import statistics
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import answer  # noqa: E402
import chatbot  # noqa: E402
import conditions  # noqa: E402
import limits  # noqa: E402
import llm  # noqa: E402
import questions  # noqa: E402
import understand  # noqa: E402
from regions import SIDO_ALIASES  # noqa: E402

CLOSED_ON = date(2026, 12, 28)
EXAM = "scenarios6.json"               # 최종 문제. 결과를 보고 고치면 다음에는 새 문제를 쓴다
FIELDS = ("target", "region", "age", "status", "income")
WORK = ("job_seeking", "employee", "college", "pre_founder", "business")
WAITS = (15, 30, 60, 60, 60)          # 무료 한도는 1분 단위라 기다렸다가 다시 부른다
BUSY_WAITS = (120,) * 10              # 서버가 붐비면(503, 시간 초과) 풀릴 때까지 더 기다린다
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
            print(f"AI가 답하지 않아 {len(rows)} / {len(cases)}개에서 멈춤")
            break
    return rows


def pause(sec: float) -> None:
    global waited
    waited += sec
    time.sleep(sec)


def patient_chat(messages, **kwargs):
    for turn, wait in enumerate((*WAITS, *BUSY_WAITS, None)):
        try:
            text, tokens, model = _real_chat(messages, **kwargs)
            models[model] = models.get(model, 0) + 1
            pause(6)             # 무료 한도가 1분에 10번이다
            return text, tokens, model
        except llm.LLMUnavailable as e:
            print("AI 실패:", e, flush=True)
            busy = re.search(r" 5\d\d|Timeout|URLError", str(e))
            if wait is None or (turn >= len(WAITS) and not busy):
                raise OutOfQuota from None      # 하루 한도가 끝났거나 너무 오래 붐빈다 → 지금까지 한 것만 저장한다
            pause(wait)


# ---------- 말에서 조건 뽑기 ----------
def load(name: str) -> list[dict]:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def read_message(case: dict) -> dict:
    before = conditions.clean_state(case["before"])
    update = understand.parse(chatbot._gov, case["message"], before, case["asked"], patient_chat)
    alone = {"single_household": True} if update.state["household"] == 1 else {}      # "혼자 산다"를 가족 수 1명으로 들어도 같은 말이다
    return {"id": case["id"], "got": {**{k: update.state[k] for k in FIELDS}, "status": {**update.state["status"], **alone}}, "intent": update.intent, "dropped": update.dropped,
            "topic": update.state["topic"], "terms": update.state["terms"], "names": update.state["names"]}


def read_income(case: dict) -> dict:
    """처음 하는 말로 듣는다. 혼자 산다고만 했어도 가족 수 1명으로 센다."""
    update = understand.parse(chatbot._gov, case["message"], conditions.clean_state({}), None, patient_chat)
    state = update.state
    got = {"household": conditions.household_size(state), "earnings": state["earnings"], **({"percent": state["percent"]} if "percent" in case else {})}
    return {"id": case["id"], **got, "intent": update.intent, "right": update.intent != "unclear" and got == {k: case[k] for k in got}}      # 읽지 못한 답은 틀린 것이다


def read_words(case: dict) -> dict:
    """이번 말로 정해지는 칸만 견준다. 모두 맞아야 1개로 센다."""
    before = conditions.clean_state({"topic": case["known"]["topic"] or "", "status": case["known"]["status"]})
    update = understand.parse(chatbot._gov, case["message"], before, case["asked"], patient_chat, case["shown"])
    state = update.state
    short = {full: name for name, full in reversed(SIDO_ALIASES.items())}
    got = {"intent": "skip" if update.skip else update.intent, "life": state["life"] or "none", "age": state["age"], "remove": update.removed, "topic_null": state["topic"] == before["topic"],
           "region": ["모름", update.place] if update.place else [short[state["region"][0]], state["region"][1]] if state["region"] else None}
    wrong = {k: got[k] for k, v in case["expected"].items() if got[k] != v}
    return {"id": case["id"], "right": not wrong and update.intent != "unclear", "wrong": wrong, "topic": state["topic"], "terms": state["terms"], "names": state["names"], "need": state["need"], "dropped": update.dropped}


def read_closed(cases: list[dict]) -> dict:
    """혜택 네 개를 고른 것처럼 확인시키고, 접수가 끝났다고 했는지만 본다. 정답은 두 AI가 따로 적어 같은 것만 쓴다."""
    import confirm
    from matcher import Hit
    where = {it["id"]: n for n, it in enumerate(chatbot._gov.items)}
    raw = []

    def chat(messages, **kwargs):
        raw.append(patient_chat(messages, **kwargs))
        return raw[-1]
    picks = [Hit(where[c["benefit"]], 1.0, {}) for c in cases]
    state = conditions.clean_state({"topic": cases[0]["name"], "need": f"{cases[0]['name']} 같은 지원을 찾는다"})
    with mock.patch.object(confirm.cards, "today", return_value=CLOSED_ON):      # 정답을 적은 날. 다른 날 풀면 끝난 것이 달라진다
        got = confirm.check(chatbot._gov, picks, picks, state, "", len(picks), chat)
    said = {row.get("number"): row.get("last_day") for row in llm.read_json(raw[-1][0]).get("checks", [])} if got.done else {}
    closed = getattr(got, "closed", None)      # 고치기 전 버전은 코드가 날짜로 안 것만 끝난 것으로 표시한다
    if closed is None:
        closed = {h.idx for h in picks if confirm.cards.is_closed(chatbot._gov.items[h.idx], CLOSED_ON)}
    return {"rows": [{"id": c["id"], "expected": c["closed"], "said": said.get(n), "shown": hit.idx in closed, "read": bool(got.done)} for n, (c, hit) in enumerate(zip(cases, picks), 1)]}


def solve_parts(names: list[str]) -> None:
    results = {"data_date": chatbot._gov.collected_at[:10]}
    for name in names:
        cases = load(f"{name}.json")
        if name.startswith("closed"):                             # 화면처럼 네 개씩 묻는다. 자료에서 사라진 혜택은 뺀다
            here = {it["id"] for it in chatbot._gov.items}
            cases = [c for c in cases if c["benefit"] in here]
            rows = [r for group in as_far_as_possible(read_closed, [cases[n:n + 4] for n in range(0, len(cases), 4)]) for r in group["rows"]]
            alarms, missed = ([r["id"] for r in rows if r["shown"] is not r["expected"] and r["shown"] is wrong] for wrong in (True, False))
            print(f"[기한] {len(rows)}개. 끝난 것 {sum(r['expected'] for r in rows)}개 중 놓친 것 {missed}, 끝나지 않았는데 끝났다고 한 것 {alarms}, 확인하지 못한 것 {[r['id'] for r in rows if not r['read']]}", models)
        else:
            rows = as_far_as_possible({"extraction": read_message, "words": read_words}.get(name, read_income), cases)
            if name == "extraction":
                answers = {c["id"]: c for c in cases}
                for r in rows:
                    r["right"] = r["intent"] != "unclear" and r["got"] == {k: answers[r["id"]]["expected"][k] for k in FIELDS}
            print(f"[{name}] 맞음 {sum(r['right'] for r in rows)} / {len(rows)}, 틀린 것 {[r['id'] for r in rows if not r['right']]}", models)
        results[name] = rows
        save(results)


def ask_card(case: dict) -> dict:
    """답이 맞는지와 자격을 단정했는지는 AI 여러 개가 따로 판정한다. 여기서는 답을 남긴다."""
    raw = []

    def chat(messages, **kwargs):
        raw.append(patient_chat(messages, **kwargs))
        return raw[-1]
    text, _ = answer.reply([it for it in chatbot._gov.items if it["id"] == case["benefit"]], chat, case["message"])
    return {"id": case["id"], "answer": text, "raw": raw[-1][0]}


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
        if r["mode"] != "unavailable" and r["checked"]:
            break
        retries += 1
    seconds["message" if data.get("message") else "button"].append(time.perf_counter() - waited - start)
    return r


def run_new(scenario: dict) -> dict:
    """첫마디로 시작해 봇이 묻는 것에만 답하고, 질문이 끝나면 멈춘다. 고른 혜택이 없으면 화면에 대신 보이는 혜택을 센다. 앞의 best개가 '가장 맞는 혜택'이다."""
    keep = lambda r: {"hits": [[h["id"], h["name"], h["org"]] for h in r["hits"] + r["maybe"] or r["others"]], "picked": len(r["hits"] + r["maybe"]), "best": 0 if r["loose"] else len(r["hits"]), "checked": r["checked"],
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


# 고치기 전 버전은 그 버전의 평가 코드로 돌린다. 다시 묻는 횟수는 새 버전과 같다
CURRENT = """
import json, sys
sys.path[:0] = [sys.argv[1], sys.argv[1] + "/eval"]
import run_eval, limits, llm
llm.chat, limits.DEFAULT_DAILY_LIMIT = run_eval.patient_chat, 10_000
run_eval.WAITS += (120,) * 10      # 새 버전과 같은 만큼 기다린다
rows = run_eval.as_far_as_possible(run_eval.run_new, json.load(open(sys.argv[2], encoding="utf-8")))
print(json.dumps({"shown": {r["id"]: r["last"]["hits"] for r in rows}, "retries": run_eval.retries}))
"""


def run_version(code: str, folder: str, cases: list[dict]) -> dict:
    """다른 버전을 따로 띄워 마지막 줄의 JSON을 받는다. 실패하면 이유를 보여 주고 빈 결과를 돌려준다 (다른 버전의 결과는 남긴다)."""
    exam = HERE / "part.json"
    exam.write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    done = subprocess.run([sys.executable, "-c", code, folder, str(exam)], capture_output=True, text=True,
                          encoding="utf-8", cwd=folder, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    print(*[line for line in done.stdout.splitlines()[:-1]], done.stderr[-2000:], sep="\n")
    return {} if done.returncode else json.loads(done.stdout.strip().splitlines()[-1])


def save(results: dict) -> None:
    """한 부분이 끝날 때마다 저장한다. 뒤에서 실패해도 AI 한도를 쓴 결과를 잃지 않게 한다."""
    results["models"] = models
    (HERE / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    llm.chat, limits.DEFAULT_DAILY_LIMIT = patient_chat, 10_000
    os.environ["GEMINI_MODEL_2"] = ""                # 모델이 섞이지 않게 첫 Gemini 모델만 쓴다
    if sys.argv[1] == "--parts":
        solve_parts(sys.argv[2:])
        return
    if sys.argv[1] == "--dev":                       # 고치는 동안에는 연습용 문장만 푼다
        cases = load("dev.json")
        for case, r in zip(cases, as_far_as_possible(read_message, cases)):
            right = r["got"] == case["expected"] and bool(r["topic"]) == case["has_topic"]
            print("O" if right else "X", case["message"], "" if right else json.dumps([r, case["expected"]], ensure_ascii=False), r["topic"], r["terms"], r["names"])
        print(models)
        return
    if sys.argv[1] == "--income":
        cases = {c["id"]: c for c in load("income.json")}
        rows = as_far_as_possible(read_income, list(cases.values()))
        for r in rows:
            c = cases[r["id"]]
            print("O" if r["right"] else "X", c["message"], "" if r["right"] else f"→ 가족 {r['household']} 소득 {r['earnings']} (정답 {c['household']}, {c['earnings']})")
        heard = [r["id"] for r in rows if r["earnings"] is not None and cases[r["id"]]["earnings"] is None]
        print(f"맞음 {sum(r['right'] for r in rows)} / {len(rows)}, 소득이 아닌 돈을 소득으로 들은 것 {heard}", models)
        save({"income": rows})
        return
    if sys.argv[1] == "--words":
        cases = {c["id"]: c for c in load("words.json")}
        rows = as_far_as_possible(read_words, list(cases.values()))
        for r in rows:
            print("O" if r["right"] else "X", cases[r["id"]]["message"], "" if r["right"] else json.dumps([r["wrong"], cases[r["id"]]["expected"]], ensure_ascii=False))
        print(f"맞음 {sum(r['right'] for r in rows)} / {len(rows)}", models)
        save({"words": rows})
        save({"words": rows, "cards": as_far_as_possible(ask_card, load("card_questions.json"))})
        return
    practice, part = sys.argv[1] == "--practice", sys.argv[2] if len(sys.argv) > 2 else ""
    results = {"data_date": chatbot._gov.collected_at[:10]}
    if part != "extraction":
        cases = load("scenarios5.json" if practice else EXAM)
        results |= {"talks": [], "new": {}, "current": {}, "retries": {"new": 0, "current": 0}}
        parts = max(1, len(cases) // 20)                 # 20개쯤씩 두 버전을 번갈아 푼다. 한도가 중간에 끝나도 끝난 묶음은 비교할 수 있다
        for part_cases in (cases[n::parts] for n in range(parts)):
            rows = as_far_as_possible(run_new, part_cases)
            results["talks"] += rows
            results["new"] |= {r["id"]: r["last"]["hits"] for r in rows}
            results["seconds"] = {k: {"count": len(v), "median": round(statistics.median(v), 2), "max": round(max(v), 2)} for k, v in seconds.items() if v}
            results["retries"]["new"] = retries
            save(results)
            if practice:
                continue
            current = run_version(CURRENT, sys.argv[1], part_cases)
            results["current"] |= current.get("shown", {})
            results["retries"]["current"] += current.get("retries", 0)
            save(results)
            if len(rows) < len(part_cases):
                break
        if practice:
            return
    if part != "talk":
        results["extraction"] = as_far_as_possible(read_message, load("extraction.json"))
    save(results)
    print("저장 완료", models)
    if part != "extraction" and not results["current"]:
        sys.exit("다른 버전의 결과가 비어 있음")


if __name__ == "__main__":
    main()
