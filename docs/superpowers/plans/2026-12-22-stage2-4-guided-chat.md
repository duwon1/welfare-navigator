# 2~4단계: 대화로 이끄는 혜택 찾기 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 편하게 말하면 조건을 알아듣고, 맞지 않는 혜택을 거르고, 결과를 가장 많이 바꾸는 질문을 하나씩 하는 챗봇으로 바꾼 뒤, 전후를 숫자로 비교한다.

**Architecture:** AI는 말을 조건으로 바꾸고(1회) 답 문장을 쓴다(1회). 거르기, 순위, 다음 질문은 AI 없는 순수 함수가 정한다. 대화 상태는 브라우저가 들고 있고 서버는 매번 다시 검사한다.

**Tech Stack:** Python 3.12, Flask, unittest, 화면은 지금처럼 라이브러리 없는 JavaScript

**Spec:** `docs/superpowers/specs/2026-12-22-guided-chat-design.md` (4~7번, 9번)

## Global Constraints

- 1단계 배포 코드가 `main`에 합쳐진 뒤 시작한다. 1단계의 제한(체험 코드, 하루 50회, 1분 20회, 64KB, 주민등록번호 가리기)을 모두 유지한다.
- 받을 수 있는지 판정하지 않는다. "받을 수 있습니다"라고 쓰지 않는다.
- 조건을 모르는 혜택은 빼지 않고 "확인 필요"로 표시한다.
- 사용자가 말하지 않은 조건은 화면에 나타나면 안 된다.
- 소득과 민감 정보(장애, 질병, 보훈, 한부모, 다문화, 북한이탈)는 봇이 먼저 묻지 않는다.
- 새 라이브러리를 더하지 않는다.
- 상위 4개를 보여 주고 "더 보기"로 4개씩 늘린다. 연속 질문 최대 3개.

## Review Focus

1. "저는 40, 어머니는 70인데 어머니 혜택이요"처럼 두 사람이 나오는 말 → 40이 어머니 나이로 들어가면 안 된다. (Task 4)
2. "28살 아니고 38살이에요"처럼 고쳐 말하는 경우 → 이전 값이 남지 않아야 한다. (Task 4)
3. 브라우저가 보낸 상태를 누가 고친 경우(없는 조건, 음수 나이, 아주 긴 글) → 오류 없이 버려야 한다. (Task 2)
4. 조건을 너무 좁혀 결과가 0개인 경우 → 빈 화면이 아니라 어떤 조건을 지우면 되는지 알려 줘야 한다. (Task 5)
5. AI를 못 쓰는 일반 방문자 → 버튼과 조건 줄만으로 끝까지 쓸 수 있어야 한다. (Task 5, 6)

## 파일 구성

| 파일 | 하는 일 |
|---|---|
| `collect.py` (수정) | `supportConditions`를 받아 혜택에 합치기 |
| `conditions.py` (새로) | 조건 목록, 상태 검사, 혜택 하나와 조건 비교 |
| `matcher.py` (새로) | 거르기와 순위 |
| `questions.py` (새로) | 다음 질문 고르기 |
| `understand.py` (새로) | AI로 말을 조건으로 바꾸기, AI가 없을 때의 대체 |
| `chatbot.py` (수정) | 위를 이어 한 번의 대화를 처리 |
| `app.py`, `templates/index.html`, `static/` (수정) | 요청 형식, 조건 줄, 답변 버튼 |
| `eval/` (새로) | 문제 세트와 채점 |

---

### Task 1: 조건 데이터 받고 얼마나 채워졌는지 재기

**Files:** Modify `collect.py`, `tests/test_collect.py` · Create `tools/condition_stats.py`

**Interfaces:** Produces 정부24 항목의 `cond: {"age": [시작, 끝] | null, "flags": ["JA0327", ...]}`. 조건 자료가 없는 항목은 `cond: null`.

- [ ] **Step 1: 실패하는 테스트:** 서비스ID로 합쳐짐 / 값이 `Y`인 코드만 `flags`에 들어감 / 나이가 비면 `age`는 `null` / `strict`에서 조건 자료가 전체의 90% 미만이면 `False` / `strict=False`면 조건 없이도 저장
- [ ] **Step 2: 구현.** 주소 `https://api.odcloud.kr/api/gov24/v3/supportConditions`. 기존 `fetch_page`가 주소를 받을 수 있게 고쳐 함께 쓴다.
- [ ] **Step 3: 재기.** 작성자가 `.env`에 `DATA_GO_KR_KEY`를 넣은 뒤 `python collect.py --strict`, `python tools/condition_stats.py`. 출력: 나이가 채워진 비율, 코드별 건수, 묶음(하는 일, 가구, 소득)의 모든 코드가 켜진 비율, `Y`가 아닌 값의 종류.
- [ ] **Step 4: 여기서 판단한다.** 나이가 채워진 정부24 혜택이 **50% 미만이면 멈추고** 작성자와 다시 정한다. 코드 값의 형태가 `Y`가 아니면 Step 1~2를 실제 형태에 맞춘다.
- [ ] **Step 5:** 측정값을 `docs/process/condition-coverage.md`에 적고 커밋

### Task 2: 조건 검사와 비교

**Files:** Create `conditions.py`, `tests/test_conditions.py`

**Interfaces:**
- `clean_state(raw: object) -> dict` — 항상 `{"target", "region": [시도, 시군구] | None, "age": [작은 값, 큰 값] | None, "status": {이름: bool}, "income": 1~5 | None, "topic": str, "terms": [str], "skipped": [str], "asked": int}`를 돌려준다. 틀린 값은 버린다. 나이는 0~120, `topic`은 100자.
- `judge(item: dict, state: dict) -> dict[str, str]` — 사용자가 말한 조건마다 `"match" | "mismatch" | "unknown"`
- `STATUS: dict[str, tuple[str, str, bool]]` — 이름 → (정부24 코드, 화면 이름, 봇이 먼저 물어도 되는지). 스펙 5번 표를 그대로 옮긴다.

- [ ] **Step 1: 실패하는 테스트**

```python
AGE = [((28, 28), [19, 34], "match"), ((40, 40), [19, 34], "mismatch"),
       ((30, 39), [19, 34], "unknown"), ((28, 28), None, "unknown")]      # 일부만 겹치면 모름
def test_yes_matches_listed_status(self):         # 구직 중=True, flags에 JA0327 → match
def test_yes_without_the_flag_is_unknown(self):   # 구직 중=True, 직장인 코드만 있음 → unknown
def test_no_excludes_only_single_target(self):    # 구직 중=False, 묶음에 JA0327 하나뿐 → mismatch, 둘 이상 → unknown
def test_other_city_is_mismatch(self):            # 부천시 사용자, 성동구 혜택
def test_only_province_known_is_unknown(self):    # 경기도만 앎, 부천시 혜택
def test_birth_topic_never_excludes_by_age(self): # 임신 중·출산 조건 또는 찾는 내용이 출산·육아·보육 → unknown
def test_forged_state_is_cleaned(self):           # {"age": [-5, 999], "status": {"hack": True}, "topic": "가"*5000}, None, [] → 오류 없음
```

- [ ] **Step 2:** FAIL 확인 → 구현 → PASS → 커밋

### Task 3: 거르기, 순위, 다음 질문

**Files:** Create `matcher.py`, `questions.py`, `tests/test_matcher.py`, `tests/test_questions.py` · Modify `gov.py`

**Interfaces:**
- `GovIndex.scores(text: str) -> dict[int, tuple[float, float]]` — 지역을 뺀 내용 점수와 일치율(기존 `search`에서 떼어 낸다)
- `matcher.rank(index, state) -> list[Hit]` — `Hit(idx, score, judged)`. 스펙 6번의 후보 기준을 지킨 전체 후보를 점수순으로
- `questions.choose(index, state) -> Question | None` — `Question(field, options, change, candidates)`. `change`는 상위 10개 중 바뀌는 평균 개수
- 설정값: `TOP_N=10`, `MIN_CHANGE=2`, `MIN_CANDIDATES=4`, `MAX_IN_A_ROW=3`

- [ ] **Step 1: 실패하는 테스트** (작은 혜택 목록을 직접 만들어 쓴다)

```python
def test_mismatch_is_removed_and_unknown_stays(self):
def test_matching_condition_ranks_higher(self):
def test_empty_topic_lists_benefits_with_a_match(self):
def test_ai_terms_count_less_than_users_words(self):   # terms로만 걸린 혜택은 topic으로 걸린 혜택보다 아래
def test_picks_the_question_that_changes_results_most(self):
def test_status_question_can_win_over_region_and_age(self):  # 순위만 바꾸는 질문도 뽑힌다
def test_never_repeats_skipped_or_known(self):
def test_never_asks_income_or_sensitive(self):
def test_stops_after_three_in_a_row(self):
def test_stops_when_results_barely_change(self):
```

- [ ] **Step 2: 구현.** 질문을 고를 때 내용 점수는 한 번만 계산하고 조건 점수만 다시 더한다.
- [ ] **Step 3: 속도 확인.** 실제 데이터로 `rank`와 `choose`를 합쳐 PC에서 300ms 이하. 넘으면 후보를 상위 500개로 줄인다.
- [ ] **Step 4:** PASS → 커밋

### Task 4: 문제 세트, 그리고 말을 조건으로 바꾸기

**Files:** Create `eval/extraction.json`(60개), `eval/scenarios.json`(20개), `understand.py`, `tests/test_understand.py`

**Interfaces:**
- `understand.parse(message: str, state: dict, asked: str | None, chat) -> Update` — `Update(state, intent, dropped)`. `intent`는 `"search" | "detail" | "other"`, `dropped`는 근거가 없어 버린 조건
- `understand.parse_without_ai(message, state, asked) -> Update` — 나이와 지역은 기존 정규식, 나머지는 `topic`

- [ ] **Step 1: 문제 세트 초안.** 고쳐 말하기, 두 사람, 짧은 대답("28", "네"), 조건이 없는 말을 각각 5개 이상 넣는다. 시나리오는 첫마디, 질문에 답할 사실, 정답 혜택(실제 데이터의 서비스ID 여러 개)으로 쓴다. **작성자가 정답을 확인한 뒤 커밋하고, 이후 결과에 맞춰 고치지 않는다.**
- [ ] **Step 2: 실패하는 테스트** (AI 응답은 가짜 JSON)

```python
def test_condition_without_quote_in_message_is_dropped(self):
def test_unknown_field_or_value_is_dropped(self):
def test_correction_replaces_old_value(self):          # "28살 아니고 38살" → [38, 38]
def test_changing_target_clears_personal_conditions(self):  # 지역과 topic만 남는다
def test_two_people_uses_the_target_person(self):      # 어머니 70만 남는다
def test_short_answer_uses_the_pending_question(self): # asked="age", "28" → [28, 28]
def test_broken_json_falls_back_without_ai(self):
def test_terms_are_limited_to_three(self):
```

- [ ] **Step 3:** 구현 → PASS → 커밋

### Task 5: 한 번의 대화 처리

**Files:** Modify `chatbot.py`, `app.py`, `cache.py`, `tests/test_chatbot.py`, `tests/test_app.py`

**Interfaces:** `POST /api/chat`
- 요청: `{"message"?, "state"?, "asked"?, "shown"?: [id], "offset"?}`. `message`가 없으면(버튼, 조건 수정, 더 보기) **AI를 부르지 않는다.**
- 응답: `{"state", "answer", "hits": [카드 + "matched", "to_check"], "total", "question": {"field", "text", "options"} | null, "notices", "mode", "ai_open"}`

- [ ] **Step 1: 실패하는 테스트:** 첫 답부터 혜택이 나옴 / 버튼·조건 수정은 AI 호출 0회 / 메시지 하나에 AI 최대 2회이고 하루 횟수는 1회 / "그건 어디서 신청해?"는 `shown`의 자료만 씀 / 0개일 때 지우면 결과가 생기는 조건을 알려 줌 / AI가 없을 때도 질문과 버튼이 나옴 / 문장에 "받을 수 있습니다"가 있으면 준비된 문장으로 바꿈 / 샘플 34개는 공공데이터가 있으면 나오지 않음 / 캐시는 메시지와 상태가 모두 같을 때만 쓰임
- [ ] **Step 2:** 구현. 기존 테스트 중 바뀐 동작을 확인하던 것만 새 형식으로 고친다.
- [ ] **Step 3:** 전체 테스트 PASS → 커밋

### Task 6: 화면

**Files:** Modify `templates/index.html`, `static/style.css` · Create `static/chat.js`(지금 화면에 든 코드를 옮긴다)

- [ ] **Step 1:** 스펙 4번 화면대로 대상 선택, 조건 줄(✕로 지우기, + 조건 추가), 카드의 "맞음 / 확인 필요", 답변 버튼과 건너뛰기, 더 보기, 처음부터. 키보드로도 모두 쓸 수 있게 한다.
- [ ] **Step 2: 브라우저로 확인** (가짜 AI, 375px과 1280px): 말하기 → 조건이 보임 → 버튼으로 답하기 → 조건 지우기 → 대상 바꾸기 → 더 보기 → 처음부터. 체험 코드 없이도 같은 흐름을 끝까지 해 본다. 가로로 넘치지 않고 콘솔 오류가 없어야 한다.
- [ ] **Step 3:** 커밋

### Task 7: 전후 비교와 README

**Files:** Create `eval/run_eval.py`, `docs/process/evaluation.md` · Modify `README.md`

- [ ] **Step 1: 채점 도구.** 스펙 9번 방법 그대로. 이전 버전은 커밋 `a835e3d`를 별도 폴더로 꺼내 같은 데이터 파일을 쓴다. 중간 결과를 저장해 AI 한도가 끝나면 이어서 할 수 있게 한다.
- [ ] **Step 2: 실행.** 실제 AI 호출은 약 250회로 예상한다. 작성자에게 알리고 시작한다.
- [ ] **Step 3: 기록.** 조건을 맞게 뽑은 비율(목표 90%), 만들어 낸 조건(목표 0건), 상위 4개에 정답이 든 비율 전후, 평균 질문 수, 틀린 사례와 이유. 목표에 못 미쳐도 그대로 적는다.
- [ ] **Step 4:** README를 새 화면, 흐름도, 평가 숫자로 고친다. 전체 테스트 PASS → 커밋
- [ ] **Step 5:** 전체 변경을 새 검토자에게 확인받고, 작성자 승인 뒤 push와 배포

## 이번에 하지 않는 것

의미 기반 검색, 온통청년 API, 마감 알림, 회원가입, 대화 저장.
