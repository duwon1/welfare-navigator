"""고른 혜택을 확인하는 단계(confirm.py)를 바꾸기 전과 뒤를 같은 후보로 견준다.

python eval/compare.py practice [예전 confirm.py]    채점이 끝난 연습 문제(confirm_practice.json)의 후보를 두 확인에게 읽힌다. 예전 것이 없으면 새 확인만
python eval/compare.py exam <예전 confirm.py>        새 상황을 첫마디부터 푼다. 채점은 grade.py 로 한다
(필요: GEMINI_API_KEY, data/ 의 혜택 자료)

알아듣기와 고르기는 한 번만 하고, 두 확인이 같은 후보를 읽는다. 그래서 차이는 확인 단계에서만 나온다.
질문에 답하는 동안의 고르기와 확인은 다음 질문과 마지막 화면에 쓰이지 않으므로 AI를 부르지 않는다. 상황 하나에 AI를 네 번 부른다.
"""
import importlib.util
import json
import sys
from unittest import mock

import run_eval

import chatbot
import conditions
import llm
import picker
import understand
from matcher import Hit


def load_before(path: str):
    spec = importlib.util.spec_from_file_location("confirm_before", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["confirm_before"] = module
    spec.loader.exec_module(module)
    return module


def _row(checked) -> dict:
    items = chatbot._gov.items
    return {"hits": [[items[h.idx]["id"], items[h.idx]["name"], items[h.idx]["org"]] for h in checked.best + checked.maybe], "picked": len(checked.best + checked.maybe), "best": len(checked.best)}


def _recorded(chat, said: list):
    """AI의 답을 said에 남기는 chat. 왜 그렇게 골랐는지 나중에 볼 수 있다."""
    def recorded(messages, **kwargs):
        said.append(chat(messages, **kwargs))
        return said[-1]
    return recorded


def solve(case: dict, before) -> dict:
    heard, sent, old, said = [], [], [], []
    parse, turn, check = understand.parse, chatbot.turn, chatbot.confirm.check

    def listen(*args, **kwargs):
        heard.append(parse(*args, **kwargs))
        return heard[-1]

    def send(data):
        sent.append(data)
        return turn(data)

    def both(index, picks, pool, state, message, total, chat, direct):
        after = check(index, picks, pool, state, message, total, _recorded(chat, said), direct)
        old[:] = [before.check(index, picks, pool, state, message, total, chat, direct)]
        return after
    fresh = mock.patch.object(chatbot.cache, "get", lambda key: None)
    with fresh, mock.patch.object(chatbot.understand, "parse", listen), mock.patch.object(chatbot, "turn", send), mock.patch.object(chatbot.picker, "pick", lambda *a: picker.Pick([], False, 0)):
        row = run_eval.run_new(case)
    with fresh, mock.patch.object(chatbot.understand, "parse", lambda *a, **k: heard[-1]), mock.patch.object(chatbot.confirm, "check", both):
        last = run_eval.turn(sent[-1])
    return {**{k: row[k] for k in ("id", "talk", "state")}, "last": run_eval.kept(last), "before": _row(old[0]) if old else {"hits": [], "picked": 0, "best": 0}, "said": said[-1][0] if said else ""}


def practice(case: dict, before) -> dict:
    number = {it["id"]: n for n, it in enumerate(chatbot._gov.items)}
    state = conditions.clean_state({**case["state"], "need": case["first"]})
    picks = [Hit(number[id], 0.0, conditions.judge(chatbot._gov.items[number[id]], state)) for id, _ in case["picks"] if id in number]
    said = []
    args = (chatbot._gov, picks, picks, state, "", len(picks), _recorded(run_eval.patient_chat, said), True)
    row = {"id": case["id"], "after": _row(chatbot.confirm.check(*args)), "said": said[0][0]}
    return {**row, "before": _row(before.check(*args))} if before else row


def score(rows: list[dict], cases: list[dict], which: str) -> dict:
    right = {(c["id"], id): good for c in cases for id, good in c["picks"]}
    marks = [([right[r["id"], h[0]] for h in r[which]["hits"]], r[which]["best"]) for r in rows]
    top, shown = [x for m, best in marks for x in m[:best]], [x for m, _ in marks for x in m]
    return {"top": (sum(top), len(top)), "shown": (sum(shown), len(shown)), "situations": (sum(any(m) for m, _ in marks), len(marks))}


def main() -> None:
    mode, before = sys.argv[1], load_before(sys.argv[2]) if len(sys.argv) > 2 else None
    llm.chat, run_eval.limits.DEFAULT_DAILY_LIMIT = run_eval.patient_chat, 10_000
    run_eval.os.environ["GEMINI_MODEL_2"] = ""           # 모델이 섞이지 않게 한다
    results = {"data_date": chatbot._gov.collected_at[:10], "read": sum(bool((it.get("facts") or {}).get("say")) for it in chatbot._gov.items)}
    if mode == "practice":
        cases = run_eval.load("confirm_practice.json")
        rows = run_eval.as_far_as_possible(lambda c: practice(c, before), cases)
        for which in ("before", "after") if before else ("after",):
            print(which, score(rows, cases, which))
        run_eval.save({**results, "practice": rows})
        return
    cases = run_eval.load(run_eval.EXAM)
    parts = max(1, len(cases) // 20)
    cases = [c for n in range(parts) for c in cases[n::parts]]      # 한도가 중간에 끝나도 분야가 고르게 남는다
    for start in range(0, len(cases), 10):
        rows = run_eval.as_far_as_possible(lambda c: solve(c, before), cases[start:start + 10])
        results["talks"] = results.get("talks", []) + rows
        results |= {"current": {r["id"]: r["before"]["hits"] for r in results["talks"]}, "current_best": {r["id"]: r["before"]["best"] for r in results["talks"]}}
        run_eval.save(results)
        if len(rows) < 10 and start + 10 < len(cases):
            break
    print("푼 상황", len(results["talks"]), run_eval.models)


if __name__ == "__main__":
    main()
