"""고른 혜택을 확인하는 단계(confirm.py)를 바꾸기 전과 뒤를 같은 후보로 견준다. 고치는 동안 쓰는 연습이다.

python eval/compare.py [예전 confirm.py]    채점이 끝난 혜택(confirm_practice.json)을 두 확인에게 읽힌다. 예전 것이 없으면 새 확인만   (필요: GEMINI_API_KEY, data/ 의 혜택 자료)
"""
import importlib.util
import json
import sys

import run_eval

import chatbot
import conditions
import llm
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
    before = load_before(sys.argv[1]) if len(sys.argv) > 1 else None
    llm.chat, run_eval.limits.DEFAULT_DAILY_LIMIT = run_eval.patient_chat, 10_000
    run_eval.os.environ["GEMINI_MODEL_2"] = ""           # 모델이 섞이지 않게 한다
    results = {"data_date": chatbot._gov.collected_at[:10], "read": sum(bool((it.get("facts") or {}).get("say")) for it in chatbot._gov.items)}
    cases = run_eval.load("confirm_practice.json")
    rows = run_eval.as_far_as_possible(lambda c: practice(c, before), cases)
    for which in ("before", "after") if before else ("after",):
        print(which, score(rows, cases, which))
    run_eval.save({**results, "practice": rows})


if __name__ == "__main__":
    main()
