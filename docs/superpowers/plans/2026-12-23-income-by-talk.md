# 소득을 대화로 받기 작업 계획

> 만들 때의 기록이다. 구현을 마쳤다. 그 뒤 사용자의 말을 읽는 방법은 바뀌었다. 지금 구조는 [AI와 코드의 역할 나누기](../specs/2026-12-24-ai-code-roles-design.md)에 있다.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. 작성자가 "계획 세우고 만들어줘"라고 승인해 이 세션에서 바로 실행한다.

**Goal:** 가족 수와 월 소득을 말하면 기준 중위소득 비율을 계산해 혜택 찾기에 쓰고, "조건 추가" 창을 없앤다.

**Architecture:** 새 `income.py`가 금액 표와 계산을 맡는다. `conditions.clean_state`가 `household`와 `earnings`로 `income`과 `percent`를 채우므로 순위, 고르기, 카드는 전처럼 `income`만 보면 된다.

**Tech Stack:** Python 3.12, Flask, 바닐라 JS, unittest

**Spec:** `docs/superpowers/specs/2026-12-23-income-by-talk-design.md`

## Global Constraints
- 금액은 설계의 표 그대로. 계산은 AI에게 맡기지 않는다.
- 소득이 안 맞아도 혜택을 빼지 않는다.
- 화면의 말은 쉬운 존댓말. 기존 코드 방식(한 줄 주석, 긴 줄)을 따른다.
- 테스트: `E:/261215_bucheon_chatbot_cdw/.venv/Scripts/python -m unittest discover -s tests`
- push, 병합, 배포, 이슈 답글은 하지 않는다.

## Review Focus
1. 소득이 0인 사람: 0을 "모름"으로 여기지 않는다 (Task 1, 2)
2. 월세·빚 금액을 소득으로 잘못 듣기: 근거가 메시지에 없으면 버리고, 지시문에 적는다 (Task 3). 실제 AI로는 Task 6에서 잰다
3. 소득 표시를 지웠는데 옛 구간이 남기 (Task 2, 5)
4. 가족 수를 고친 뒤 옛 금액 버튼으로 고른 구간이 남기 (Task 2, 3)
5. "혼자 살아요"라고 한 사람에게 가족 수를 또 묻기 (Task 2, 4)

### Task 1: 금액 표와 계산 — `income.py`, `tests/test_income.py`
**Produces:** `today() -> date`, `percent(household: int, earnings: int, on: date) -> int`(올림), `bracket(percent: int) -> int`(1~5), `limits(household: int, on: date) -> list[int]`(50·75·100·200%의 만원, 10만원 단위 반올림)
- [ ] 실패하는 테스트: 2026년 (2, 250)=60, (1, 200)=78, (4, 0)=0; 2027년 (2, 250)=56; 8명은 2026년 9,515,150+959,198; 2025년은 2026년 표, 2030년은 2027년 표; bracket 50→1 51→2 75→2 76→3 100→3 101→4 200→4 201→5 0→1; limits(2, 2026)=[210, 310, 420, 840]
- [ ] 구현, 통과, 커밋

### Task 2: 상태 — `conditions.py`, `tests/test_conditions.py`
**Produces:** 상태 키 `household`(1~20|None), `earnings`(0~100000|None), `percent`(int|None); `household_size(state) -> int|None`; `statuses(state) -> dict`; `without(state, name)`은 `understand.py`에 그대로 두고 규칙만 더한다
- [ ] 실패하는 테스트
  - `clean_state({"household": 2, "earnings": 250})` → income 2, percent 60. `earnings`만 있으면 income None. 소득 0은 income 1
  - `earnings`가 있으면 브라우저가 보낸 `income`과 `percent`는 믿지 않는다. 없으면 `income`은 그대로 두고 percent는 None
  - 혼자 산다고 했으면 `household` 없이도 1명으로 계산
  - `household` 3이면 1인가구 전용 혜택은 mismatch, 1이면 match
  - `contradicts`: `household`나 `earnings`가 바뀌거나 지워지면 True, 새로 생기면 False
- [ ] 구현, 통과, 커밋

### Task 3: 알아듣기 — `understand.py`, `picker.py`, `tests/test_understand.py`, `tests/test_picker.py`
**Consumes:** Task 2의 상태 키. **Produces:** AI 답의 칸 `household`(정수), `earnings`([{"amount": 만원, "per": "month"|"year"}…], 검토 뒤 금액마다 단위를 붙이게 바꿈)
- [ ] 실패하는 테스트
  - 월 250 → 250, [200, 300] → 500, 연 3600 → 300, 음수·빈 목록·모르는 per·숫자 아닌 값은 버림, 근거가 메시지에 없으면 버림
  - 가족 수를 새로 말하면 금액 없이 고른 구간은 지우고 1인가구 표시도 지운다. "이제 혼자 살아요"는 가족 수를 지운다
  - 비율을 직접 말하면 `earnings`를 지운다. 같은 말에 금액도 있으면 금액이 이긴다
  - `without`: `earnings`·`income`은 셋(earnings, income, percent)을 함께, `household`는 금액 없이 고른 구간도 함께 지운다
  - `picker.situation`에 "가족 2명"과 "기준 중위소득 51~75% (약 60%)"
- [ ] 구현, 통과, 커밋

### Task 4: 묻기와 알리기 — `questions.py`, `chatbot.py`, `tests/test_matcher.py`, `tests/test_chatbot.py`
- [ ] 실패하는 테스트
  - `earnings`만 알면 주제 다음으로 `household`를 묻는다(1~7명 버튼). 건너뛰었거나 혼자 산다고 했으면 묻지 않는다
  - 가족 수만 알면 다른 질문이 없을 때 `earnings`를 묻는다(구간 버튼 5개, 값은 `{"income": 1..5}`). 아무 말도 없으면 묻지 않는다
  - 가족 수를 알면 `single_household`는 묻지 않는다
  - 소득을 들으면 알림: "월 250만원을 가족 모두의 소득으로 볼게요. 다른 소득이 있으면 합쳐서 말씀해 주세요."
  - 물은 것에 엉뚱한 답을 하면 그 질문은 건너뛴 것으로 한다
- [ ] 구현, 통과, 커밋

### Task 5: 화면 — `templates/index.html`, `static/chat.js`, `static/style.css`, `app.py`, `chatbot.py`
- [ ] "조건 추가" 버튼과 창, 그 모양과 코드, 창에서만 쓰던 `sido` 설정과 `_official_region`을 지운다
- [ ] 조건 표시: "가족 2명", "월 250만원 · 중위소득 약 60%". 지우기 규칙은 Task 3의 `without`과 같게
- [ ] 두 질문의 건너뛰기 버튼은 "잘 모르겠어요"
- [ ] 가짜 AI 서버로 PC와 휴대폰 화면에서 말하기 → 묻기 → 누르기 → 지우기를 실제로 해 보고 화면을 남긴다. 커밋

### Task 6: 실제 AI로 잴 준비 — `eval/income.json`, `eval/run_eval.py`, `eval.yml`, `eval/README.md`
- [ ] 코드를 모르는 AI가 소득을 말하는 문장 40개와 정답(household, earnings)을 쓴다. 소득이 아닌 금액이 나오는 문장을 10개 넣는다. 다른 AI가 정답을 따로 적어 맞는지 본다
- [ ] `run_eval.py --income`과 커밋 제목 `[평가 소득]`. 기준은 40개 중 38개 이상, 소득이 아닌 금액을 소득으로 들은 것 0개
- [ ] 커밋. 실제로 돌리는 것은 작성자 승인을 받은 뒤

### 마무리
- [ ] 전체 테스트, 처음부터 끝까지 코드 검토 한 번, 고치기. README는 병합할 때 화면 사진과 함께 고친다
