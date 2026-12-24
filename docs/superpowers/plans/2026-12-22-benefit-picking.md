# 혜택 고르기 개선 작업 계획

> 만들 때의 기록이다. 구현을 마쳤다. 그 뒤 낱말 규칙은 없앴다. 지금 구조는 [AI와 코드의 역할 나누기](../specs/2026-12-24-ai-code-roles-design.md)에 있다.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (작성자가 직접 실행을 기본으로 정함) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** AI가 제도 이름을 떠올려 넓게 찾고, 후보 20개에서 정말 맞는 혜택만 최대 4개 골라 보여 준다.

**Architecture:** 말을 알아듣는 AI 호출이 제도 이름(`names`)도 돌려주고, 코드가 거르기와 순위를 맡아 후보 20개를 추린다. 새 파일 `picker.py`가 한 번의 AI 호출로 고르기와 답변 쓰기를 함께 한다. 상태는 지금처럼 브라우저가 들고 있다.

**Tech Stack:** Python 3.12, Flask, unittest, 순수 자바스크립트, Gemini `gemini-3.5-flash-lite`(예비 Groq `gpt-oss-20b`)

**Spec:** [혜택 고르기 개선 설계](../specs/2026-12-22-benefit-picking-design.md)

## Global Constraints

- 작업 브랜치는 `feat/guided-chat`. push는 작성자에게 매번 승인받는다. `main`에 합치지 않는다.
- 새 라이브러리, 새 AI 모델, 로컬 모델을 넣지 않는다.
- 후보 20개, 보여 주는 혜택 최대 4개, 제도 이름 최대 5개(하나에 20자), 제도 이름의 비중 0.5. 평가 결과를 보고 바꾸지 않는다.
- 메시지 하나에 AI 최대 2번, 버튼과 조건 수정은 1번, 더 보기는 0번. 하루 기본 제한은 100회.
- 지시문의 예시에 `eval/`의 상황, 혜택 이름, 정답을 쓰지 않는다.
- AI 없이 고르는 흉내를 내지 않는다. AI를 못 쓰면 `TRY_LATER` 안내만 한다.
- "받을 수 있다"는 단정과 자료에 없는 숫자를 막는 검사를 유지한다. 대화, 조건, 키를 기록에 남기지 않는다.
- 테스트: `.venv/Scripts/python -m unittest discover -s tests`

## Review Focus

1. AI의 문장이 고르지 않은 후보의 이름을 말함 → 준비된 문장으로 바꾼다. (Task 2)
2. AI가 `true`, `"3"`, 99, 같은 번호를 돌려줌 → 쓸 수 있는 번호만 남긴다. (Task 2)
3. 사는 곳을 모르는데 후보가 모두 지역 혜택임 → AI를 부르지 않고 관련 있을 수 있는 혜택으로 보여 준다. (Task 3)
4. "생활비"를 찾다가 버튼으로 다른 내용을 고름 → 앞의 제도 이름이 남아 엉뚱한 결과가 나오지 않는다. (Task 1)
5. `names`가 없는 예전 화면의 상태나 이상한 `exclude` 값이 옴 → 오류 없이 답한다. (Task 1, 3)

## 파일

| 파일 | 맡는 일 |
|---|---|
| `picker.py` (새로) | 후보 20개 추리기, AI에게 보낼 글, 고른 번호와 문장 검사 |
| `understand.py`, `conditions.py`, `matcher.py`, `questions.py` | 제도 이름을 받고, 검사하고, 검색에 쓰고, 찾는 것이 바뀌면 비우기 |
| `chatbot.py`, `limits.py` | 한 번의 대화에 고르기를 연결, 하루 제한 |
| `static/chat.js` | 고른 혜택과 "관련 있을 수 있는 혜택"을 나눠 보여 주기 |
| `eval/scenarios2.json`, `eval/score.py` (새로), `eval/run_eval.py`, `.github/workflows/eval.yml` | 새 상황 20개로 세 버전 비교 |

---

### Task 1: 제도 이름으로 넓게 찾기

**Files:**
- Modify: `conditions.py`(`clean_state`), `understand.py`(`PROMPT`, `SCHEMA`, `parse`), `matcher.py`(`content_scores`), `questions.py`(`OPTIONS["topic"]`), `chatbot.py`(`_listen`, `turn`의 loose 검색), `static/chat.js`(`EMPTY`, 대상 바꾸기)
- Test: `tests/test_conditions.py`, `tests/test_understand.py`, `tests/test_matcher.py`, `tests/test_chatbot.py`

**Interfaces:**
- Produces: `conditions.MAX_NAMES = 5`. `clean_state()`의 결과에 `"names": list[str]`가 항상 있다. AI 답의 `names` 칸(문자열 목록, `terms` 바로 뒤).

- [ ] **Step 1: 실패하는 테스트** (기존 도우미 `state()`, `understood()`, `ParseTests.parse()`를 쓴다)

```python
# test_conditions.py
def test_scheme_names_are_cleaned(self):
    self.assertEqual(conditions.clean_state({})["names"], [])
    self.assertEqual(conditions.clean_state({"names": "장제급여"})["names"], [])
    got = conditions.clean_state({"names": ["가" * 30, 3, " 장제급여 ", "나", "다", "라", "마"]})["names"]
    self.assertEqual(got, ["가" * 20, "장제급여", "나", "다", "라"])

# test_understand.py
def test_scheme_names_follow_the_topic(self):
    new = self.parse("장례 치를 돈이 없어요", {"topic": "장례비", "terms": [], "names": ["장제급여"]}).state
    self.assertEqual(new["names"], ["장제급여"])
    kept = self.parse("저는 40살이에요", {"topic": "없음", "names": ["엉뚱한 제도"]}, before=new).state
    self.assertEqual(kept["names"], ["장제급여"])

# test_matcher.py: 이름에 "장제급여"가 있는 혜택 하나와 관련 없는 혜택들로 만든 index
def test_scheme_name_finds_a_benefit_with_different_letters(self):
    without, with_name = (matcher.rank(index, conditions.clean_state({"topic": "장례비", "names": n})) for n in ([], ["장제급여"]))
    self.assertEqual((len(without), index.items[with_name[0].idx]["name"]), (0, "장제급여"))

# test_chatbot.py
def test_choosing_another_topic_clears_old_scheme_names(self):
    for option in chatbot.questions.OPTIONS["topic"]:
        self.assertEqual(option["set"]["names"], [])
```

- [ ] **Step 2:** 실행 → 네 테스트가 `names` 때문에 실패
- [ ] **Step 3: 구현.** `content_scores`는 `[*state["terms"], *state["names"]]`에 `TERM_WEIGHT`(0.5)를 쓴다. `parse`는 `terms`를 바꾸는 바로 그 경우에만 `names`도 바꾼다. `conditions.about_birth`에는 넣지 않는다(조건으로 삼지 않는다). `_listen`의 "같은 말로도 찾아봤어요" 안내에 `names`도 겹치지 않게 더한다. loose 검색은 `"names": []`로도 비운다. 지시문에 더할 문구:

```
- names: 그 필요를 덜어 줄 수 있는, 실제로 있는 제도나 공공기관 지원의 이름 최대 5개. 사용자가 쓴 말과 글자가 달라도 같은 필요를 다루면 쓴다 ("장례 치를 돈이 없어요" → "장제급여", "사망일시금"). 지역 이름이나 "지원", "혜택"처럼 뜻이 넓은 말만 쓰지 않고, 이름이 확실하지 않으면 쓰지 않는다. topic이 "없음"이면 빈 목록
```

- [ ] **Step 4:** 전체 테스트 PASS
- [ ] **Step 5:** 커밋 `feat: AI가 떠올린 제도 이름으로도 찾기`

### Task 2: AI가 고르고 말하기

**Files:**
- Create: `picker.py`, `tests/test_picker.py`
- Modify: `chatbot.py` (`REPLY_PROMPT`, `_spoken_answer`를 `picker.py`로 옮기고 지운다)

**Interfaces:**
- Consumes: `matcher.Hit(idx, score, judged)`, `conditions.is_regional(item)`, `conditions.TARGETS`, `llm.LLMUnavailable`, `chat(messages, max_tokens=..., schema=...) -> (글, 토큰, 모델)`
- Produces:
  - `POOL = 20`, `SHOW = 4`
  - `candidates(index, hits: list[Hit], state: dict) -> list[Hit]`
  - `Pick(hits: list[Hit], text: str, tokens: int)` (frozen dataclass). `text`가 빈 문자열이면 AI의 문장을 쓸 수 없다는 뜻이다.
  - `pick(index, pool: list[Hit], state: dict, message: str, total: int, question: str, chat) -> Pick`. AI를 못 쓰거나 답을 읽을 수 없으면 `LLMUnavailable`.
  - `PROMISE_RE`와 `is_safe(text, context) -> bool`은 `picker.py`에 두고 `chatbot._detail`이 가져다 쓴다.
  - `FIELD_LABELS`는 `conditions.py`로 옮겨 두 파일이 함께 쓴다.

- [ ] **Step 1: 실패하는 테스트.** 혜택 25개짜리 index, `reply(picks, text)`가 `{"picks": ..., "text": ...}` JSON을 돌려주는 가짜 `chat`

```python
def test_pool_is_the_first_twenty(self):
    self.assertEqual(len(picker.candidates(INDEX, HITS, state(region=["경기도", ""]))), 20)
def test_local_benefits_wait_until_the_region_is_known(self):
    # HITS[0]은 부천시 혜택
    self.assertNotIn(HITS[0], picker.candidates(INDEX, HITS, state()))
    self.assertIn(HITS[0], picker.candidates(INDEX, HITS, state(region=["경기도", "부천시"])))
def test_picks_keep_the_order_and_drop_bad_numbers(self):
    got = self.pick([3, 1, 3, 99, 0, True, "2"], "골랐어요.")
    self.assertEqual(got.hits, [POOL[2], POOL[0]])
def test_at_most_four(self):
    self.assertEqual(len(self.pick([1, 2, 3, 4, 5], "골랐어요.").hits), 4)
def test_nothing_fits(self):
    self.assertEqual(self.pick([], "없어요.").hits, [])
def test_unusable_text_is_dropped_but_picks_stay(self):
    for bad in ("받을 수 있습니다.", "매달 20만원이에요.", f"{NAME_OF_UNPICKED}도 있어요."):
        got = self.pick([1], bad)
        self.assertEqual((got.text, got.hits), ("", [POOL[0]]))
def test_unreadable_reply_is_unavailable(self):
    for bad in ("엉뚱한 말", '{"picks": "1"}'):
        with self.assertRaises(llm.LLMUnavailable): self.pick_raw(bad)
def test_ai_is_told_that_the_region_is_unknown(self):
    self.assertIn("사는 곳: 모름", self.sent(state()))
```

- [ ] **Step 2:** 실행 → `picker` 모듈이 없어 실패
- [ ] **Step 3: 구현.** 답 형식은 `picks`(정수 목록) 다음 `text`(문자열)이고 `strict` 규칙(모두 required, additionalProperties false)을 지킨다. 후보 한 줄은 `번호. 이름 (기관) 내용: 요약 100자 / 대상: 100자`이고 복지로 혜택은 대상을 뺀다. 숫자 검사(`is_safe`)의 context는 조건, 찾는 것, 사용자의 말, 고른 혜택의 이름, 전체 개수, 고른 개수, 다음 질문만이다. 후보 본문은 넣지 않는다(금액이 통과하지 않게). 고르지 않은 후보의 이름은, 고른 혜택 이름의 일부가 아닐 때만 막는다. 다음 질문이 있는데 문장에 `?`가 없으면 질문을 줄바꿈으로 붙인다. `message`가 비면 `[사용자의 말]` 줄을 뺀다. 지시문의 고르기 규칙:

```
- 사용자가 도와 달라고 한 그 문제를 직접 덜어 주는 혜택만 고른다. 낱말만 겹치고 목적이 다른 혜택은 고르지 않는다.
- 사용자에게 없는 자격(특정 직업, 장애, 질병, 특정 기관 이용자 등)이 꼭 있어야 하는 혜택은 고르지 않는다. 소득처럼 아직 모르는 조건은 이유로 삼아 빼지 않는다.
- 더 많은 사람이 받을 수 있고 문제를 더 크게 덜어 주는 혜택을 앞에 둔다.
- 맞는 것이 적으면 적게 고르고, 하나도 없으면 빈 목록을 넣는다. 개수를 채우려고 고르지 않는다.
```

  말하기 규칙은 지금 `REPLY_PROMPT`의 것을 그대로 옮기고 "이름은 고른 혜택에서만 한두 개 말한다"로 바꾼다.
- [ ] **Step 4:** `tests.test_picker` PASS (전체 테스트는 Task 3에서 맞춘다)
- [ ] **Step 5:** Task 3과 함께 커밋한다(이 시점에는 `chatbot.py`가 아직 연결되지 않았다)

### Task 3: 한 번의 대화에 연결하기

**Files:**
- Modify: `chatbot.py`(`turn`, `_plain_answer`), `limits.py`, `.env.example`, `README.md`(하루 100회)
- Test: `tests/test_chatbot.py`, `tests/test_limits.py`

**Interfaces:**
- Consumes: Task 2의 `picker.candidates`, `picker.pick`
- Produces: 응답에 `others: list[카드]` 추가. 요청에 `exclude: list[str]` 추가.
  - `hits`: AI가 고른 혜택. `total`: 조건을 통과한 전체 개수
  - `others`: 관련 있을 수 있는 혜택. 고른 것이 0개일 때 앞의 4개, `offset`이나 `exclude`가 온 더 보기 요청일 때 `exclude`를 뺀 나머지의 `offset`부터 4개. 그 밖에는 빈 목록
  - 더 보기는 `{state, offset, exclude}`로 부르고 `offset`은 `exclude`를 뺀 목록에서의 위치다. `hits`는 비고 `question`은 `None`이다.

- [ ] **Step 1: 테스트 고치기.** 도우미 `picked(*numbers, text="골랐어요.")`를 만들고, 두 번째 AI 답을 쓰던 테스트를 이것으로 바꾼다. 바뀐 동작의 테스트:

```python
def test_only_picked_benefits_are_shown(self):
    r = self.turn({"message": "월세가 부담돼요"}, self.MONTHLY, picked(2, 1))
    self.assertEqual((len(r["hits"]), r["others"], r["total"], r["mode"]), (2, [], 13, "ai"))
def test_button_calls_ai_once_and_the_same_state_uses_the_cache(self):
    data = {"state": state(topic="월세", age=[20, 29])}
    self.turn(data, picked(1)); self.assertEqual(self.ai.call_count, 1)
    self.assertEqual((self.turn(data)["mode"], self.ai.call_count), ("cache", 0))
def test_nothing_picked_shows_related_benefits_apart(self):
    r = self.turn({"state": state(topic="월세")}, picked())
    self.assertEqual((r["hits"], len(r["others"])), ([], 4))
    self.assertIn("딱 맞는 혜택을 고르지 못했어요", r["answer"])
def test_more_shows_the_rest_without_ai(self):
    r = self.turn({"state": state(topic="월세"), "offset": 0, "exclude": ["y1"]})
    self.assertEqual((r["hits"], len(r["others"]), r["question"], self.ai.call_count), ([], 4, None, 0))
    self.assertNotIn("y1", [h["id"] for h in r["others"]])
def test_only_local_candidates_without_a_region_skip_the_ai(self):
    # 부천시 혜택(b1)에만 걸리는 말로 찾는다
    r = self.turn({"state": state(topic="부천 월세 지원 전용")})     # index를 b1만으로 바꿔 끼운다
    self.assertEqual((r["hits"], [h["id"] for h in r["others"]], self.ai.call_count), ([], ["b1"], 0))
def test_failure_while_picking_only_gives_guidance(self):
    for data, replies in (({"message": "월세"}, [self.MONTHLY]), ({"state": state(topic="월세")}, [])):
        r = self.turn(data, *replies, llm.LLMUnavailable("한도"))
        self.assertEqual((r["mode"], r["hits"], r["others"]), ("unavailable", [], []))
def test_plain_answer_tells_how_many_were_picked(self):
    r = self.turn({"state": state(topic="월세")}, picked(1, 2, text="받을 수 있습니다."))
    self.assertTrue(r["answer"].startswith("‘월세’ 관련 혜택 13개 중에서 2개를 골랐어요."))
```

  `BadInputTests`에 `{"exclude": "y1"}`, `{"exclude": [1, {}]}`, `names`가 없는 상태를 더한다. `test_limits.py`의 하루 횟수는 `range(101)`에 100이다.
- [ ] **Step 2:** 실행 → 위 테스트 실패
- [ ] **Step 3: 구현.** 순서는 알아듣기 → 순위 → 다음 질문 → 후보 추리기 → 고르고 말하기. AI는 후보가 1개 이상일 때만 부른다. 결과가 없어 조건만 맞는 혜택을 보여 주는 경우(`loose`)와 인사말은 지금처럼 고르기를 부르지 않는다. 캐시 열쇠는 더 보기를 뺀 모든 요청에 만들고, `mode`가 `ai`인 답만 저장한다. 고르기가 실패하면 `answer=TRY_LATER`, `mode="unavailable"`, `state`는 요청에 온 상태 그대로 돌려준다.
- [ ] **Step 4:** 전체 테스트 PASS
- [ ] **Step 5:** 커밋 `feat: 후보 20개에서 AI가 맞는 혜택만 고르기`

### Task 4: 화면

**Files:** Modify `static/chat.js`, `static/style.css`(필요한 경우만)

**Interfaces:** Consumes: Task 3의 `hits`, `others`, `total`, 더 보기 요청 `{state, offset, exclude}`

- [ ] **Step 1:** 고른 카드 아래에 `관련 있을 수 있는 혜택 더 보기 (N개)` 버튼을 둔다. N은 `total - hits.length - 이미 보여 준 others`이고 0이면 버튼이 없다. 처음 누르면 `관련 있을 수 있는 혜택` 제목 아래에 카드 4개가 붙고, 다시 누르면 4개씩 는다. 고른 것이 0개면 제목과 `others` 카드가 처음부터 보인다. `loose`의 제목과 동작은 그대로다. `shown`에는 화면에 있는 `hits`와 `others`의 id를 담는다(최근 12개).
- [ ] **Step 2: 브라우저로 확인** (가짜 AI, 375px과 1280px): 말하기 → 고른 카드만 보임 → 더 보기 두 번에 겹치는 카드 없음 → 버튼으로 답하기 → 하나도 안 고른 답 → 고르기 실패 때 조건과 답변 버튼이 남음 → 처음부터. 가로로 넘치지 않고 콘솔 오류가 없어야 한다.
- [ ] **Step 3:** 커밋 `feat: 고른 혜택과 관련 있을 수 있는 혜택을 나눠 보여 주기`

### Task 5: 새 평가 준비

**Files:**
- Create: `eval/scenarios2.json`, `eval/score.py`
- Modify: `eval/run_eval.py`, `.github/workflows/eval.yml`

**Interfaces:**
- Produces: `scenarios2.json`은 `scenarios.json`과 같은 칸(`id` T01~T20, `title`, `first`, `full`, `facts`)이고 `answers`는 판정 전이라 빈 목록이다. 결과 파일의 `old`(a835e3d), `current`(9fe571c), `new`는 모두 `{상황 id: [[혜택 id, 이름, 기관], ...]}`. `python eval/score.py <결과.json>`은 버전마다 정답이 나온 상황 수, 보여 준 것 중 정답 비율, 상황당 정답 수를 찍는다.

- [ ] **Step 1: 새 상황.** 지금까지의 결과, `eval/scenarios.json`, 이 계획을 보지 않는 에이전트에게 맡긴다. 형식과 `facts`에 쓸 수 있는 조건 이름만 알려 준다. 사는 곳을 말하지 않는 상황 3개 이상, 가족의 혜택을 찾는 상황 5개 이상, 서로 다른 필요 15가지 이상. 받은 뒤 `scenarios.json`과 거의 같은 상황만 다시 쓰게 하고 커밋한다. **그 뒤로는 고치지 않는다.**
- [ ] **Step 2: `run_eval.py`.** 대화 평가가 `scenarios2.json`으로 세 버전을 돌린다. 새 버전에서 보여 준 혜택은 `hits`이고, 비어 있으면 `others`다(화면에 보이므로 센다). 이제 버튼도 AI를 부르므로 `run_new`의 설명을 고치고 `_spoken_answer`를 바꿔 끼우는 줄을 지운다. `current`는 9fe571c를 꺼낸 폴더에서 그 버전의 `run_new`로 돌린다. 새 버전과 `current`는 Gemini만 쓰고, 종료된 Gemini 모델을 쓰는 `old`에만 Groq 키를 준다. 요청마다 걸린 시간(다시 부르며 기다린 시간은 뺀다)의 중간값과 최댓값을 저장한다.
- [ ] **Step 3:** 가짜 AI로 전체 흐름을 한 번 돌려 결과 파일의 모양과 `score.py` 출력을 확인한다.
- [ ] **Step 4:** 전체 테스트 PASS → 커밋 `eval: 새 상황 20개와 세 버전 비교 준비`

### Task 6: 재고 기록하기

**Files:**
- Create: `docs/process/evaluation.md`, `eval/results/picking.json`
- Modify: `eval/scenarios2.json`(`answers`), `eval/README.md`, `README.md`
- Delete: `docs/superpowers/plans/2026-12-22-stage2-4-guided-chat.md`(남은 일은 이 Task가 이어받는다)

- [ ] **Step 1:** 작성자에게 push 승인을 받는다. 커밋 제목에 `[평가]`를 넣어 대화 비교와 말 60개를 함께 돌린다. 예상 AI 호출은 약 160번이다.
- [ ] **Step 2: 판정.** 세 버전이 보여 준 혜택을 상황별로 합쳐 섞고, 버전을 적지 않는다. 판정 기준은 앞선 평가의 다섯 가지를 그대로 쓴다. Claude가 먼저 판정을 저장한 뒤 에이전트 3명이 따로 판정한다. 갈린 것은 이유를 적어 다시 판정하고 모두 같아질 때까지 반복한다.
- [ ] **Step 3: 채점.** 목표: 정답이 나온 상황 18 / 20 이상, 정답 비율 75% 이상, 두 숫자 모두 `old`보다 낮지 않음, 말 60개 중 54개 이상. 못 미치면 그대로 적고 작성자와 다음을 정한다.
- [ ] **Step 4: 기록.** `docs/process/evaluation.md`에 36/60 → 58/60 → 이번 결과, 연습 상황 20개로 원인을 찾은 과정, 방법 비교, 새 상황 20개의 결과, 틀린 사례를 적는다. 정답은 "AI 교차 판정"이라고 쓴다. README에는 핵심 숫자와 바뀐 흐름, 기본 모델을 적는다.
- [ ] **Step 5:** 전체 테스트 PASS → 커밋 → 브랜치 전체를 새 검토자에게 확인받는다.
- [ ] **Step 6:** 작성자 승인을 받아 push와 PR. 실험 브랜치 `try/rerank`, `try/embedding`과 작업 폴더 `E:\wn-try-*` 삭제도 이때 함께 묻는다.
