"""한 버전의 코드로 질문을 풀고, 화면에 보인 혜택을 마지막 줄에 JSON으로 적는다. public.py 가 버전마다 그 폴더에서 따로 띄운다.

python public_run.py <질문.json> <기다리는 시간의 배수>
버전마다 평가 코드가 달라서, 기다리기와 다시 묻기는 여기 것 하나를 모든 버전에 똑같이 쓴다.
"""
import json
import sys
import time

sys.path.insert(0, ".")
import chatbot  # noqa: E402
import limits  # noqa: E402
import llm  # noqa: E402

WAITS = (15, 30, 60, 60, 60)      # 1분 한도에 걸리면 기다렸다 다시 부른다
BUSY = (120,) * 10                # 서버가 붐비면 더 기다린다
SHOWN = 4                         # 화면에 한 번에 보이는 혜택 수
wait = float(sys.argv[2])
real = llm.chat


class OutOfQuota(Exception):
    pass


def chat(messages, **kwargs):
    for sec in (*WAITS, *BUSY, None):
        try:
            answer = real(messages, **kwargs)
            time.sleep(6 * wait)      # 1분에 10번까지
            return answer
        except llm.LLMUnavailable as e:
            print("AI 실패:", e, flush=True)
            if sec is None or (sec == BUSY[0] and "429" in str(e)):
                raise OutOfQuota from None
            time.sleep(sec * wait)


llm.chat, limits.DEFAULT_DAILY_LIMIT = chat, 10_000
if hasattr(chatbot, "_spoken_answer"):      # 맨 처음 버전은 안내 문장도 AI가 썼다. 보여 주는 혜택과 상관없어 부르지 않는다
    chatbot._spoken_answer = lambda chat, message, state, names, total, question, plain: (plain, 0)
rows = {}
for case in json.load(open(sys.argv[1], encoding="utf-8")):
    try:
        for _ in range(3):            # 답을 읽지 못하면 세 번까지 묻는다
            r = chatbot.turn({"message": case["q"]})
            if r["mode"] != "unavailable" and r.get("checked", True):
                break
    except OutOfQuota:
        break
    picked = r["hits"] + r.get("maybe", [])
    rows[case["id"]] = {"shown": [[h["id"], h["name"], h["org"]] for h in (picked or r["others"])[:SHOWN]], "picked": 0 if r.get("loose") else len(picked[:SHOWN])}
print(json.dumps(rows))
