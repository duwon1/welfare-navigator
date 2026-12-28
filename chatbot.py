"""대화 한 번을 처리한다: 알아듣기(AI) → 거르기·순위·다음 질문(코드) → 고르기(AI) → 읽고 확인하기(AI) → 칸 나누기와 말하기(코드).

이 파일은 순서만 정한다. 뜻을 읽는 일은 understand, picker, confirm, answer가 AI에게 맡긴다.

상태(조건, 건너뛴 질문)는 브라우저가 들고 있다가 매번 보낸다. 서버는 저장하지 않고 받을 때마다 다시 검사한다.
버튼과 조건 수정은 message 없이 오며 고르기와 확인에만 AI를 부르고, 더 보기는 AI를 부르지 않는다. AI를 쓸 수 없으면 안내만 한다.
"""
import json

import answer
import cache
import candidates
import cards
import conditions
import confirm
import gov
import limits
import llm
import matcher
import picker
import privacy
import questions
import understand

MAX_INPUT_CHARS = 300      # 입력 길이 제한
PAGE = 4                   # 고른 혜택이 없을 때 처음 보여 주는 관련 혜택 수
MORE = 50                  # 아래로 내릴 때 한 번에 이어 보내는 수. 적으면 빨리 내릴 때 1분 20번 제한에 걸려 다음 질문이 막힌다
MAX_SHOWN = 12             # '그건 어디서 신청해?'에 쓸, 화면에 있는 혜택 수

GREETING = "안녕하세요! 어떤 도움이 필요하신지 편하게 말씀해 주세요."
NO_DATA = "혜택 자료를 아직 준비하지 못했어요. 잠시 후 다시 시도해 주세요."
TRY_LATER = "지금은 AI를 쓸 수 없어요. 잠시 후 다시 시도해 주세요."
USED_UP = "오늘 쓸 수 있는 AI 횟수를 다 썼어요. 내일 다시 찾아 주세요."
SAY_AGAIN = "제가 잘 알아듣지 못했어요. 다시 한번 말씀해 주시겠어요?"
SEE_MORE = "지금 조건으로는 앞에서 보여 드린 혜택이 가장 가까워요. 혜택 목록 끝의 ‘더 보기’를 누르면 관련 혜택을 더 볼 수 있고, 상황을 더 알려 주시면 다시 골라 드릴게요."
KEEP_GOING = "네, 더 찾고 싶은 혜택이 있으면 편하게 말씀해 주세요."
QUESTION_TEXT = {
    "topic": "어떤 도움을 찾고 계세요?",
    "region": "지역마다 따로 주는 혜택이 있어요. 어디에 사세요?",
    "age": "나이에 따라 받는 혜택이 달라져요. 나이가 어떻게 되세요?",
    "work": "하는 일에 따라 결과가 많이 달라져요. 지금 어떤 상황이세요?",
    "birth": "시기에 따라 혜택이 달라요. 임신 중이세요, 아니면 출산하셨어요?",
    "single_household": "혼자 사는 분을 위한 혜택이 있어요. 혼자 사세요?",
    "no_house": "집이 없는 분을 위한 혜택이 많아요. 무주택이세요?",
    "many_children": "자녀가 많은 가정을 위한 혜택이 있어요. 다자녀 가정이세요?",
    "household": "소득 기준은 가족 수에 따라 달라요. 모두 몇 명이 함께 사세요?",
    "earnings": "소득에 따라 받는 혜택이 달라져요. 가족 모두 합쳐서 세금 떼기 전 한 달에 얼마쯤 버세요?",
}
_gov = gov.load_index()    # 공공데이터. 받아 둔 파일이 없으면 None


class DailyLimitReached(llm.LLMUnavailable):
    """오늘 쓸 수 있는 AI 횟수를 다 썼다."""


def _ai_caller():
    """이 대화에서 쓸 AI 호출 함수. 처음 부를 때 하루 횟수를 한 번만 쓰고, 다 썼으면 DailyLimitReached를 낸다."""
    allowed, answered, slow = None, False, set()

    def chat(messages: list[dict], **kwargs):
        nonlocal allowed, answered
        if allowed is None:
            allowed = limits.take_daily()
        if not allowed:
            raise DailyLimitReached("하루 횟수를 다 썼다")
        try:
            result = llm.chat(messages, slow=slow, **kwargs)
        except llm.LLMUnavailable:
            if not answered:
                limits.give_back()
                allowed = None
            raise
        answered = True
        return result
    return chat


# ---------- 화면에 보낼 것 ----------
def _knows_something(state: dict) -> bool:
    return bool(state["region"] or state["age"] or state["income"] or state["household"] or state["status"])


def _relax(index, state: dict) -> list[dict]:
    """결과가 없을 때, 하나만 지우면 결과가 생기는 조건."""
    fields = [f for f in ("age", "region", "household", "income") if state[f]] + list(state["status"])
    counts = [(f, len(matcher.rank(index, understand.without(state, f)))) for f in fields]
    return [{"field": f, "label": conditions.FIELD_LABELS[f], "count": n} for f, n in counts if n]


# ---------- 말하기 ----------
def _question_text(question, state: dict) -> str:
    """가족의 혜택을 찾을 때는 누구에 대한 질문인지 밝힌다 (내 나이로 답하지 않게)."""
    who = "" if state["target"] == "me" or question.field == "topic" else f"{conditions.TARGETS[state['target']]} 기준으로 알려 주세요. "
    return who + QUESTION_TEXT[question.field]


def _answer(state: dict, best: list[str], maybe: int, checked: bool, loose: bool, relax: list[dict], others: int) -> str:
    """찾은 결과를 알리는 말. best: 가장 맞는 혜택의 이름"""
    if best:
        return f"‘{best[0]}’부터 살펴보시면 좋겠어요."
    if maybe and not checked:
        return "지금은 혜택의 내용까지 확인하지 못했어요. 함께 살펴볼 만한 혜택을 보여 드릴게요."
    if maybe:
        return "확실히 맞는 혜택은 찾지 못했어요. 대신 함께 살펴볼 만한 혜택을 보여 드릴게요."
    if others:
        return "딱 맞는 혜택을 고르지 못했어요. 대신 관련 있을 수 있는 혜택을 보여 드릴게요."
    if loose or relax:
        text = f"‘{state['topic']}’에 맞는 혜택을 찾지 못했어요."
        if relax:
            text += f" {relax[0]['label']} 조건을 지우면 {relax[0]['count']}개가 나와요."
        return text + (" 대신 말씀하신 조건에 맞는 다른 혜택을 보여 드릴게요." if loose else "")
    if state["topic"] or _knows_something(state):
        return "알맞은 혜택을 찾지 못했어요. 다른 말로 적어 보시거나 복지로와 정부24에서 직접 찾아보세요."
    return GREETING


# ---------- 한 번의 대화 ----------
def _listen(index, chat, message: str, before: dict, asked: str | None, shown: bool) -> tuple[dict, str, int, list[str]]:
    """메시지를 읽어 (새 상태, 종류, 토큰, 알릴 말)을 돌려준다."""
    update = understand.parse(index, message, before, asked, chat, shown)
    state, notices = update.state, []
    skipped = [questions.FIELD_OF.get(name, name) for name in update.removed if name != "topic"] + ([asked] if update.skip else [])
    state = conditions.clean_state({**state, "skipped": [*state["skipped"], *skipped], "asked": state["asked"] if asked else 0})
    if update.intent not in ("search", "detail"):
        return before, update.intent, update.tokens, []
    if state["target"] != before["target"]:
        cleared = before["age"] or before["status"] or before["income"] or before["household"] or before["earnings"] is not None
        notices.append(f"이제 {conditions.TARGETS[state['target']]}의 혜택을 찾아요." + (" 나이와 하는 일 같은 조건은 비웠어요." if cleared else ""))
    if state["earnings"] is not None and state["earnings"] != before["earnings"]:      # 내 월급만 말했을 수 있다
        heard = f"월 {state['earnings']:,}만원을 가족 모두의 소득으로 볼게요." if state["earnings"] else "가족 모두 소득이 없는 것으로 볼게요."
        notices.append(heard + " 다른 소득이 있으면 모두 더한 금액으로 다시 말씀해 주세요.")
    if update.place and "region" in update.dropped:
        notices.append(f"‘{update.place}’가 어디인지 찾지 못했어요. ‘서울 중구’처럼 시·도를 함께 말씀해 주세요.")
    elif update.place:
        notices.append(f"‘{update.place}’는 목록에서 찾지 못해 {state['region'][0]}로 찾았어요. 시·군·구 이름을 다시 말씀해 주시면 더 좁혀 드릴게요.")
    words, old = (list(dict.fromkeys(s["terms"] + s["names"])) for s in (state, before))
    if words and words != old:
        notices.append(", ".join(f"‘{w}’" for w in words) + " 같은 말로도 찾아봤어요.")
    return state, update.intent, update.tokens, notices


def turn(data: dict) -> dict:
    index = _gov
    message, raw, asked, shown, offset, exclude = (data.get(k) for k in ("message", "state", "asked", "shown", "offset", "exclude"))
    message = privacy.mask(message.strip())[:MAX_INPUT_CHARS] if isinstance(message, str) else ""
    if isinstance(raw, dict):
        raw = {**raw, **{k: privacy.mask(raw[k]) for k in ("topic", "need") if isinstance(raw.get(k), str)}}
    state = conditions.clean_state(raw)
    asked = asked if isinstance(asked, str) and asked in conditions.QUESTION_FIELDS else None
    shown = [s for s in shown if isinstance(s, str)][:MAX_SHOWN] if isinstance(shown, list) else []
    offset = offset if isinstance(offset, int) and offset > 0 else 0
    exclude = [s for s in exclude if isinstance(s, str)][:picker.SHOW] if isinstance(exclude, list) else []

    # hits: 가장 맞는 혜택(찾는 내용과 달라 loose면 조건만 맞는 혜택), maybe: 함께 살펴볼 혜택, others: 관련 있을 수 있는 혜택, dropped: 읽어 보니 맞지 않아 뺀 혜택의 id, keep: 화면의 혜택을 그대로 두라는 뜻
    result = {"state": state, "hits": [], "maybe": [], "others": [], "dropped": [], "checked": True, "total": 0, "loose": False, "relax": [], "question": None, "notices": [],
              "keep": False, "mode": "rules", "tokens": 0}
    if index is None:
        return {**result, "answer": NO_DATA, "mode": "unavailable"}
    before = state

    def show(hits: list, closed: set[int] = frozenset()) -> list[dict]:
        return [cards.make(index.items[h.idx], h.judged, closed=h.idx in closed) for h in hits]

    if not message and (offset or exclude):                  # 더 보기: 고른 혜택을 뺀 나머지를 검색 순서대로
        ranked = matcher.rank(index, state)
        rest = [h for h in ranked if index.items[h.idx]["id"] not in exclude]
        return {**result, "others": show(rest[offset:offset + MORE]), "total": len(ranked), "answer": ""}

    key = json.dumps([str(cards.today()), cache.make_key(message), state, asked, shown], ensure_ascii=False)      # 날짜가 바뀌면 접수가 끝난 혜택이 있을 수 있다
    if saved := cache.get(key):
        return {**saved, "mode": "cache", "tokens": 0}

    chat, tokens, intent = _ai_caller(), 0, "search"
    try:
        if message:
            state, intent, tokens, heard = _listen(index, chat, message, state, asked, bool(shown))
            result.update(state=state, tokens=tokens, notices=heard)
            if intent == "unclear":
                return {**result, "answer": SAY_AGAIN, "mode": "unavailable"}
            if intent == "detail" and (items := [it for s in shown for it in index.items if it["id"] == s]):
                text, used = answer.reply(items, chat, message)
                return {**result, "answer": text, "tokens": tokens + used, "mode": "ai", "keep": True}

            if intent == "more":
                return {**result, "answer": SEE_MORE}
        searching = bool(state["topic"] or _knows_something(state))
        if intent == "other" and searching:                  # 찾다가 "고마워요"라고 하면 못 찾았다고 하지 않는다
            return {**result, "answer": KEEP_GOING}
        ranked = matcher.rank(index, state) if searching else []
        total = len(ranked)
        if searching and not ranked and state["topic"]:
            result["relax"] = _relax(index, state)
            result["hits"] = show(matcher.rank(index, {**state, "topic": "", "terms": [], "names": []})[:PAGE])
            result["loose"] = bool(result["hits"])

        question = questions.choose(index, state)
        asking = _question_text(question, state) if question else ""
        if question:
            state = result["state"] = {**state, "asked": state["asked"] + (question.field not in ("topic", asked))}      # 무엇을 찾는지 묻는 것과 답을 못 들어 또 묻는 것은 세지 않는다
            result["question"] = {"field": question.field, "text": asking, "options": question.options,
                                  "change": question.change, "candidates": question.candidates}
        result["total"], best, maybe, care = total, [], [], ""
        if searching and (pool := candidates.build(index, ranked, state)):
            pick = picker.pick(index, pool, state, message, total, chat)
            result.update(tokens=tokens + pick.tokens, mode="ai")
            if pick.hits:
                done = confirm.check(index, pick.hits, pool, state, message, total, chat, pick.direct)
                best, maybe, care, closed = done.best, done.maybe, done.care, done.closed
                known, dropped = {h.idx for h in ranked}, {h.idx for h in done.dropped}
                result.update(tokens=result["tokens"] + done.tokens, checked=done.done, dropped=[index.items[i]["id"] for i in sorted(dropped & known)])
                ranked = [h for h in ranked if h.idx not in dropped]
            if best or maybe:                                # 글자가 걸린 혜택이 없어 준비한 안내(relax, loose)는 필요 없다
                total = result["total"] = total + sum(h.idx not in known for h in best + maybe)      # '더 보기'의 남은 수를 셀 때 쓴다
                result.update(hits=show(best, closed), maybe=show(maybe, closed), relax=[], loose=False)
        if not best and not maybe:
            result["others"] = show(ranked[:PAGE])
    except llm.LLMUnavailable as e:                          # 조건은 그대로 돌려줘서 다시 시도할 수 있게 한다
        return {**result, "state": before, "hits": [], "maybe": [], "others": [], "total": 0, "question": None, "notices": [],
                "answer": USED_UP if isinstance(e, DailyLimitReached) else TRY_LATER, "mode": "unavailable", "retry": not isinstance(e, DailyLimitReached)}
    found = _answer(state, [index.items[h.idx]["name"] for h in best], len(maybe), result["checked"], result["loose"], result["relax"], len(result["others"]))
    result["answer"] = " ".join(filter(None, [care, found])) + (f"\n{asking}" if asking else "")
    if result["mode"] == "ai" and result["checked"]:         # 확인하지 못한 답은 다른 사람에게 다시 주지 않는다
        cache.put(key, result)
    return result
